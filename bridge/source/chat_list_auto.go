package main

// Keeps the lists up to date while the bridge runs (whatsapp-agent fork).
//
// whatsapp-agent writes a plan of who belongs in which list; this applies what
// changed since the last time. It runs only when the bridge was started with
// run-bridge.ps1 -ListAuto, never while deletion is on, and has no HTTP route.
//
// The owner's own changes on the phone win: a chat they moved or took out, a chat
// in a list of their own and a list they deleted are all left alone.

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"maps"
	"os"
	"path/filepath"
	"strings"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/appstate"
	waSyncAction "go.mau.fi/whatsmeow/proto/waSyncAction"
	"go.mau.fi/whatsmeow/types"
	waLog "go.mau.fi/whatsmeow/util/log"
)

const (
	listAutoEnv  = "WHATSAPP_LIST_AUTO"
	autoInterval = time.Minute
	// More moves than this at once means something is wrong, such as lost contacts.
	autoMaxMoves = 20
)

// errAutoStop marks an error after which nothing more is changed until a restart.
// Any other error, such as no connection, is tried again.
var errAutoStop = errors.New("automatic lists stopped")

func listAutoEnabled() bool {
	return strings.EqualFold(strings.TrimSpace(os.Getenv(listAutoEnv)), "true") && !deleteChatEnabled()
}

// loadListState returns which list each chat was put in, or nil before the first run.
func loadListState(path string) (map[string]string, error) {
	data, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		return nil, nil
	} else if err != nil {
		return nil, err
	}
	state := map[string]string{}
	return state, json.Unmarshal(data, &state)
}

func saveListState(path string, state map[string]string) error {
	data, err := json.Marshal(state)
	if err != nil {
		return err
	}
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, data, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

// builtIn reports whether WhatsApp itself decides what is in this list.
func (l chatList) builtIn() bool {
	switch l.kind {
	case waSyncAction.LabelEditAction_NONE, waSyncAction.LabelEditAction_PREDEFINED, waSyncAction.LabelEditAction_CUSTOM:
		return false
	}
	return true
}

// has returns the ID under which the chat is in the list, if it is.
func (l chatList) has(ids []types.JID) (types.JID, bool) {
	for _, id := range ids {
		if !l.deleted && l.chats[id.String()] {
			return id, true
		}
	}
	return types.EmptyJID, false
}

// wantedChat is one chat of the plan. ids[0] is the ID the phone uses.
type wantedChat struct {
	ids  []types.JID
	list string
}

func wantedChats(ctx context.Context, b chatListBackend, plan []plannedList) ([]wantedChat, error) {
	var out []wantedChat
	seen := map[string]bool{}
	for _, p := range plan {
		for _, chat := range p.Chats {
			jid, err := oneToOne(chat)
			if err != nil {
				return nil, fmt.Errorf("%w: %w", errAutoStop, err)
			}
			target, _, err := b.resolve(ctx, jid)
			if errors.Is(err, errOwnChat) {
				continue
			} else if err != nil {
				return nil, err
			}
			if !seen[target.String()] {
				seen[target.String()] = true
				out = append(out, wantedChat{[]types.JID{target, jid}, p.Name})
			}
		}
	}
	return out, nil
}

// autoLists applies what changed in the plan since `state`, and returns the new state
// and how many chats it put somewhere. `save` is called after every change.
func autoLists(ctx context.Context, b chatListBackend, plan []plannedList, state map[string]string,
	save func(map[string]string) error, wait func(time.Duration)) (map[string]string, int, error) {
	wanted, err := wantedChats(ctx, b, plan)
	if err != nil {
		return state, 0, err
	}
	was := func(w wantedChat) string {
		for _, id := range w.ids {
			if name := state[id.String()]; name != "" {
				return name
			}
		}
		return ""
	}
	first := state == nil
	var changed []wantedChat
	moves := 0
	for _, w := range wanted {
		if old := was(w); old != w.list {
			changed = append(changed, w)
			if old != "" {
				moves++
			}
		}
	}
	if len(changed) == 0 {
		return state, 0, nil
	}
	if moves > autoMaxMoves {
		return state, 0, fmt.Errorf("%w: %d chats would move at once", errAutoStop, moves)
	}
	lists, err := b.readLists(ctx)
	if err != nil {
		return state, 0, err
	}
	next := maps.Clone(state)
	if first {
		next = map[string]string{}
	}

	type change struct {
		chat wantedChat
		do   []appstate.MutationInfo
	}
	var changes []change
	for _, w := range changed {
		dest, err := findList(lists, w.list)
		if err != nil {
			continue // the owner deleted or renamed the tab
		}
		key, old := w.ids[0].String(), was(w)
		var do []appstate.MutationInfo
		if old == "" {
			owned := false
			for _, l := range lists {
				if _, in := l.has(w.ids); in && !l.builtIn() {
					owned = true // it is in a list already
				}
			}
			if owned {
				next[key] = w.list
				continue
			}
		} else {
			from, err := findList(lists, old)
			id, in := from.has(w.ids)
			if err != nil || !in {
				next[key] = w.list // the owner moved it or took it out
				continue
			}
			do = append(do, appstate.BuildLabelChat(id, from.id, false).Mutations...)
		}
		if _, in := dest.has(w.ids); !in {
			do = append(do, appstate.BuildLabelChat(w.ids[0], dest.id, true).Mutations...)
		}
		changes = append(changes, change{w, do})
	}
	if err := save(next); err != nil {
		return state, 0, fmt.Errorf("%w: could not save the state: %w", errAutoStop, err)
	}

	done := 0
	for start := 0; start < len(changes); start += fillBatch {
		if start > 0 {
			wait(fillPause)
		}
		batch := changes[start:min(start+fillBatch, len(changes))]
		patch := appstate.PatchInfo{Type: appstate.WAPatchRegular}
		for _, c := range batch {
			patch.Mutations = append(patch.Mutations, c.do...)
		}
		if err := b.send(ctx, patch); err != nil {
			return next, done, fmt.Errorf("%w: WhatsApp refused the change: %w", errAutoStop, err)
		}
		for _, c := range batch {
			next[c.chat.ids[0].String()] = c.chat.list
		}
		done += len(batch)
		if err := save(next); err != nil {
			return next, done, fmt.Errorf("%w: could not save the state: %w", errAutoStop, err)
		}
	}
	return next, done, nil
}

// runListAuto looks at the plan every minute until the bridge ends.
func runListAuto(client *whatsmeow.Client, logger waLog.Logger) {
	if !listAutoEnabled() {
		return
	}
	planFile := strings.TrimSpace(os.Getenv(listPlanEnv))
	stateFile := filepath.Join("store", "list-state.json")
	state, err := loadListState(stateFile)
	if err != nil {
		logger.Errorf("LIST AUTO STOPPED: could not read the state: %v", err)
		return
	}
	logger.Infof("LIST AUTO is on")
	b := whatsmeowListBackend{whatsmeowDeleteBackend{client}}
	var applied time.Time
	for {
		time.Sleep(autoInterval)
		info, err := os.Stat(planFile)
		if err != nil || info.ModTime().Equal(applied) || b.ready() != nil {
			continue
		}
		plan, err := readPlan(planFile)
		if err != nil {
			logger.Warnf("LIST AUTO: %v", err)
			continue
		}
		ctx, cancel := context.WithTimeout(context.Background(), fillTimeout)
		var n int
		state, n, err = autoLists(ctx, b, plan, state, func(s map[string]string) error { return saveListState(stateFile, s) }, time.Sleep)
		cancel()
		if n > 0 {
			logger.Infof("LIST AUTO: %d chats sorted", n)
		}
		if errors.Is(err, errAutoStop) {
			logger.Errorf("LIST AUTO STOPPED: %v", err)
			return
		} else if err != nil {
			logger.Warnf("LIST AUTO: will try again: %v", err)
			continue
		}
		applied = info.ModTime()
	}
}
