package main

// One change to a chat list (whatsapp-agent fork, trial).
//
// WhatsApp's own lists are the tabs above the chats. This makes a list with one
// chat in it, puts one chat into a list, takes one out, or deletes a list that is
// not built in (its chats stay). "fill" does it for every chat in a plan that the
// owner approved: it only adds, in batches, and stops at the first error. It is an app-state change like the ones a linked
// desktop app makes; nothing is sent to the contact.
//
// There is no HTTP route for it. It runs once, after connecting, and only when
// the bridge was started with run-bridge.ps1 -ListAction, so nothing that talks
// to a running bridge can use it.

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/appstate"
	waSyncAction "go.mau.fi/whatsmeow/proto/waSyncAction"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	waLog "go.mau.fi/whatsmeow/util/log"
	"google.golang.org/protobuf/proto"
)

const (
	listActionEnv = "WHATSAPP_LIST_ACTION"
	listNameEnv   = "WHATSAPP_LIST_NAME"
	listChatEnv   = "WHATSAPP_LIST_CHAT"
	listPlanEnv   = "WHATSAPP_LIST_PLAN"
	// Time for the connection and the normal sync to settle first.
	listSettle  = 15 * time.Second
	listTimeout = 3 * time.Minute
	fillTimeout = 30 * time.Minute
	// Chats in one change, and the wait before the next one.
	fillBatch = 20
	fillPause = 20 * time.Second
)

// listChange is what the owner asked for: create, add, remove or delete.
type listChange struct{ action, list, chat string }

// listChangeFromEnv reports the requested change, and whether there is one.
func listChangeFromEnv() (listChange, bool) {
	c := listChange{
		action: strings.TrimSpace(os.Getenv(listActionEnv)),
		list:   strings.TrimSpace(os.Getenv(listNameEnv)),
		chat:   strings.TrimSpace(os.Getenv(listChatEnv)),
	}
	return c, c.action != ""
}

// chatList is a list as WhatsApp's servers know it. chats maps a chat ID to
// whether it is in the list now.
type chatList struct {
	id, name string
	kind     waSyncAction.LabelEditAction_ListType
	order    int32
	deleted  bool
	chats    map[string]bool
}

// named reports whether this is the list the owner means. Built-in names start
// with an invisible direction mark.
func (l chatList) named(name string) bool {
	return !l.deleted && strings.EqualFold(strings.Trim(l.name, "\u200e "), name)
}

// chatListBackend is the part of the WhatsApp client that a list change needs.
type chatListBackend interface {
	resolve(ctx context.Context, jid types.JID) (target types.JID, saved bool, err error)
	readLists(ctx context.Context) ([]chatList, error)
	send(ctx context.Context, patch appstate.PatchInfo) error
}

type whatsmeowListBackend struct{ whatsmeowDeleteBackend }

// readLists asks the server for the full state, because the bridge stores no lists.
func (b whatsmeowListBackend) readLists(ctx context.Context) ([]chatList, error) {
	byID := map[string]*chatList{}
	var order []string
	get := func(id string) *chatList {
		if byID[id] == nil {
			byID[id] = &chatList{id: id, chats: map[string]bool{}}
			order = append(order, id)
		}
		return byID[id]
	}
	handler := b.client.AddEventHandler(func(evt any) {
		switch v := evt.(type) {
		case *events.LabelEdit:
			l := get(v.LabelID)
			l.name, l.deleted = v.Action.GetName(), v.Action.GetDeleted()
			l.kind, l.order = v.Action.GetType(), v.Action.GetOrderIndex()
		case *events.LabelAssociationChat:
			get(v.LabelID).chats[v.JID.String()] = v.Action.GetLabeled()
		}
	})
	defer b.client.RemoveEventHandler(handler)
	b.client.EmitAppStateEventsOnFullSync = true
	defer func() { b.client.EmitAppStateEventsOnFullSync = false }()
	if err := b.client.FetchAppState(ctx, appstate.WAPatchRegular, true, false); err != nil {
		return nil, err
	}
	lists := make([]chatList, 0, len(order))
	for _, id := range order {
		lists = append(lists, *byID[id])
	}
	return lists, nil
}

// show logs which lists exist and what kinds of settings each collection holds.
// It changes nothing and names no chat.
func (b whatsmeowListBackend) show(ctx context.Context, logger waLog.Logger) {
	counts := map[string]int{}
	handler := b.client.AddEventHandler(func(evt any) {
		switch v := evt.(type) {
		case *events.AppState:
			if len(v.Index) > 0 {
				counts[v.Index[0]]++
			}
		case *events.LabelEdit:
			logger.Infof("LIST %q id=%s type=%s deleted=%v active=%v", v.Action.GetName(), v.LabelID,
				v.Action.GetType(), v.Action.GetDeleted(), v.Action.GetIsActive())
		}
	})
	defer b.client.RemoveEventHandler(handler)
	b.client.EmitAppStateEventsOnFullSync = true
	defer func() { b.client.EmitAppStateEventsOnFullSync = false }()
	for _, name := range []appstate.WAPatchName{appstate.WAPatchRegular, appstate.WAPatchRegularHigh, appstate.WAPatchRegularLow} {
		clear(counts)
		err := b.client.FetchAppState(ctx, name, true, false)
		logger.Infof("LIST SHOW %s: %v, error: %v", name, counts, err)
	}
	logger.Infof("LIST SHOW DONE")
}

// findList returns the one list with this name. Upper and lower case are the same.
func findList(lists []chatList, name string) (chatList, error) {
	var found []chatList
	names := []string{}
	for _, l := range lists {
		if !l.deleted {
			names = append(names, fmt.Sprintf("%q", l.name))
		}
		if l.named(name) {
			found = append(found, l)
		}
	}
	if len(found) != 1 {
		return chatList{}, fmt.Errorf("found %d lists named %q, need exactly one; WhatsApp has: %s", len(found), name, strings.Join(names, ", "))
	}
	return found[0], nil
}

// editList builds the change that makes or deletes a custom list. The library's own
// BuildLabelEdit leaves out the type, and without it the phone cannot tell a list
// from a business label.
func editList(id, name string, order int32, deleted bool) appstate.PatchInfo {
	return appstate.PatchInfo{
		Type: appstate.WAPatchRegular,
		Mutations: []appstate.MutationInfo{{
			Index:   []string{appstate.IndexLabelEdit, id},
			Version: 3,
			Value: &waSyncAction.SyncActionValue{LabelEditAction: &waSyncAction.LabelEditAction{
				Name:       proto.String(name),
				Color:      proto.Int32(0),
				Deleted:    proto.Bool(deleted),
				OrderIndex: proto.Int32(order),
				IsActive:   proto.Bool(!deleted),
				Type:       waSyncAction.LabelEditAction_CUSTOM.Enum(),
			}},
		}},
	}
}

// newList builds the change that makes a list with these chats in it, under the next
// free ID, which it also returns. IDs of deleted lists are not used again.
func newList(lists []chatList, name string, chats ...types.JID) (appstate.PatchInfo, string, error) {
	lastID, lastOrder := 0, int32(0)
	for _, l := range lists {
		if l.named(name) {
			return appstate.PatchInfo{}, "", fmt.Errorf("there is already a list named %q", name)
		}
		id, err := strconv.Atoi(l.id)
		if err != nil {
			return appstate.PatchInfo{}, "", fmt.Errorf("unexpected list ID %q", l.id)
		}
		lastID, lastOrder = max(lastID, id), max(lastOrder, l.order)
	}
	id := strconv.Itoa(lastID + 1)
	patch := editList(id, name, lastOrder+1, false)
	for _, chat := range chats {
		patch.Mutations = append(patch.Mutations, appstate.BuildLabelChat(chat, id, true).Mutations...)
	}
	return patch, id, nil
}

// deleteList deletes a list that is not built in. The chats in it stay.
func deleteList(ctx context.Context, b chatListBackend, name string) error {
	lists, err := b.readLists(ctx)
	if err != nil {
		return fmt.Errorf("could not read the lists: %w", err)
	}
	list, err := findList(lists, name)
	if err != nil {
		return err
	}
	if list.kind != waSyncAction.LabelEditAction_CUSTOM {
		return errors.New("only a list that is not built in can be deleted")
	}
	if err := b.send(ctx, editList(list.id, list.name, list.order, true)); err != nil {
		return fmt.Errorf("WhatsApp refused the change: %w", err)
	}
	if lists, err = b.readLists(ctx); err != nil {
		return fmt.Errorf("sent, but could not check it: %w", err)
	}
	if _, err := findList(lists, name); err == nil {
		return errors.New("sent, but WhatsApp did not store it")
	}
	return nil
}

// oneToOne reads the ID of a chat with one person or business.
func oneToOne(chat string) (types.JID, error) {
	jid, err := types.ParseJID(chat)
	if err != nil || jid.User == "" || jid.Device != 0 ||
		(jid.Server != types.DefaultUserServer && jid.Server != types.HiddenUserServer) {
		return types.EmptyJID, errors.New("only a one-to-one chat can be used")
	}
	return jid, nil
}

// changeList makes one change and reads the list again to see that it was stored.
func changeList(ctx context.Context, b chatListBackend, c listChange) error {
	if c.list == "" {
		return errors.New("no list name given")
	}
	switch c.action {
	case "delete":
		return deleteList(ctx, b, c.list)
	case "create", "add", "remove":
	default:
		return fmt.Errorf("unknown action %q, use create, add, remove or delete", c.action)
	}
	add := c.action != "remove"
	jid, err := oneToOne(c.chat)
	if err != nil {
		return err
	}
	target, _, err := b.resolve(ctx, jid)
	if err != nil {
		return err
	}
	lists, err := b.readLists(ctx)
	if err != nil {
		return fmt.Errorf("could not read the lists: %w", err)
	}
	var list chatList
	var patch appstate.PatchInfo
	if c.action == "create" {
		if patch, _, err = newList(lists, c.list, target); err != nil {
			return err
		}
	} else {
		if list, err = findList(lists, c.list); err != nil {
			return err
		}
		inList := false
		for _, id := range []types.JID{target, jid} {
			if list.chats[id.String()] {
				target, inList = id, true // the phone may have used the other ID
				break
			}
		}
		if add && inList {
			return errors.New("the chat is already in the list")
		}
		if !add && !inList {
			return errors.New("the chat is not in the list")
		}
		patch = appstate.BuildLabelChat(target, list.id, add)
	}
	if err := b.send(ctx, patch); err != nil {
		return fmt.Errorf("WhatsApp refused the change: %w", err)
	}
	if lists, err = b.readLists(ctx); err != nil {
		return fmt.Errorf("sent, but could not check it: %w", err)
	}
	if list, err = findList(lists, c.list); err != nil {
		return fmt.Errorf("sent, but could not check it: %w", err)
	}
	if list.chats[target.String()] != add {
		return errors.New("sent, but WhatsApp did not store it")
	}
	return nil
}

// plannedList is one list in the plan file that whatsapp-agent writes.
type plannedList struct {
	Name  string   `json:"name"`
	Chats []string `json:"chats"`
}

func readPlan(path string) ([]plannedList, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, fmt.Errorf("could not read the plan: %w", err)
	}
	var plan struct {
		Lists []plannedList `json:"lists"`
	}
	if err := json.Unmarshal(data, &plan); err != nil {
		return nil, fmt.Errorf("could not read the plan: %w", err)
	}
	return plan.Lists, nil
}

// fillStep is one change: chats for one list, which may not exist yet.
type fillStep struct {
	list  string
	chats []types.JID
}

// planSteps checks the whole plan before anything is sent, and leaves out chats that
// are in their list already.
func planSteps(ctx context.Context, b chatListBackend, lists []chatList, plan []plannedList) ([]fillStep, error) {
	var steps []fillStep
	names, seen := map[string]bool{}, map[string]string{}
	for _, p := range plan {
		name := strings.TrimSpace(p.Name)
		if name == "" || names[strings.ToLower(name)] {
			return nil, fmt.Errorf("the plan has a list without a name or twice: %q", name)
		}
		names[strings.ToLower(name)] = true
		have := map[string]bool{}
		for _, l := range lists {
			if !l.named(name) {
				continue
			}
			if l.builtIn() {
				return nil, fmt.Errorf("%q is a built-in list", name)
			}
			if _, err := findList(lists, name); err != nil {
				return nil, err // two lists with this name
			}
			have = l.chats
		}
		var missing []types.JID
		for _, chat := range p.Chats {
			jid, err := oneToOne(chat)
			if err != nil {
				return nil, err
			}
			target, _, err := b.resolve(ctx, jid)
			if errors.Is(err, errOwnChat) {
				continue
			} else if err != nil {
				return nil, err
			}
			if other, ok := seen[target.String()]; ok {
				if other != name {
					return nil, errors.New("the plan has the same chat in two lists")
				}
				continue // the same person under an old and a new ID
			}
			seen[target.String()] = name
			if !have[target.String()] && !have[jid.String()] {
				missing = append(missing, target)
			}
		}
		for start := 0; start < len(missing); start += fillBatch {
			steps = append(steps, fillStep{name, missing[start:min(start+fillBatch, len(missing))]})
		}
	}
	return steps, nil
}

// fillLists adds the planned chats to their lists, makes lists that are missing, and
// reports how many chats it added. It never takes a chat out of a list.
func fillLists(ctx context.Context, b chatListBackend, plan []plannedList, wait func(time.Duration)) (int, error) {
	if len(plan) == 0 {
		return 0, errors.New("the plan is empty")
	}
	lists, err := b.readLists(ctx)
	if err != nil {
		return 0, fmt.Errorf("could not read the lists: %w", err)
	}
	steps, err := planSteps(ctx, b, lists, plan)
	if err != nil {
		return 0, err
	}
	added := 0
	for i, step := range steps {
		if i > 0 {
			wait(fillPause)
		}
		patch := appstate.PatchInfo{Type: appstate.WAPatchRegular}
		if list, err := findList(lists, step.list); err == nil {
			for _, chat := range step.chats {
				patch.Mutations = append(patch.Mutations, appstate.BuildLabelChat(chat, list.id, true).Mutations...)
			}
		} else {
			var id string
			if patch, id, err = newList(lists, step.list, step.chats...); err != nil {
				return added, err
			}
			edit := patch.Mutations[0].Value.GetLabelEditAction()
			lists = append(lists, chatList{id: id, name: step.list, kind: edit.GetType(), order: edit.GetOrderIndex()})
		}
		if err := b.send(ctx, patch); err != nil {
			return added, fmt.Errorf("WhatsApp refused the change: %w", err)
		}
		added += len(step.chats)
		fmt.Printf("LIST FILL: %d chats added so far, change %d of %d\n", added, i+1, len(steps))
	}
	if lists, err = b.readLists(ctx); err != nil {
		return added, fmt.Errorf("sent, but could not check it: %w", err)
	}
	if steps, err = planSteps(ctx, b, lists, plan); err != nil {
		return added, fmt.Errorf("sent, but could not check it: %w", err)
	}
	if len(steps) > 0 {
		return added, errors.New("sent, but WhatsApp did not store all of it")
	}
	return added, nil
}

// runListChange makes the change the owner started the bridge for, once.
func runListChange(client *whatsmeow.Client, logger waLog.Logger) {
	c, on := listChangeFromEnv()
	if !on {
		return
	}
	timeout := listTimeout
	if c.action == "fill" {
		timeout = fillTimeout
	}
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	time.Sleep(listSettle)
	b := whatsmeowListBackend{whatsmeowDeleteBackend{client}}
	err := b.ready()
	if err == nil && c.action == "show" {
		b.show(ctx, logger)
		return
	}
	if err == nil && c.action == "fill" {
		var added int
		plan, err := readPlan(strings.TrimSpace(os.Getenv(listPlanEnv)))
		if err == nil {
			added, err = fillLists(ctx, b, plan, time.Sleep)
		}
		if err != nil {
			logger.Errorf("LIST FILL FAILED after %d chats: %v", added, err)
			return
		}
		logger.Infof("LIST FILL DONE: %d chats added, and WhatsApp stored them", added)
		return
	}
	if err == nil {
		err = changeList(ctx, b, c)
	}
	if err != nil {
		logger.Errorf("LIST CHANGE FAILED (%s, %q): %v", c.action, c.list, err)
		return
	}
	logger.Infof("LIST CHANGE DONE (%s, %q): WhatsApp stored it. Check the phone.", c.action, c.list)
}
