package main

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"go.mau.fi/whatsmeow/appstate"
	waSyncAction "go.mau.fi/whatsmeow/proto/waSyncAction"
	"go.mau.fi/whatsmeow/types"
)

const (
	listTestChat = "919800000001@s.whatsapp.net"
	ownTestChat  = "919800000000@s.whatsapp.net"
)

type fakeListBackend struct {
	lists   []chatList
	readErr error
	sendErr error
	ignore  bool // the server accepts the change but does not store it
	sent    []appstate.PatchInfo
}

func (f *fakeListBackend) resolve(_ context.Context, jid types.JID) (types.JID, bool, error) {
	if jid.String() == ownTestChat {
		return types.EmptyJID, false, errOwnChat
	}
	if jid.String() == listTestChat {
		return types.NewJID("555", types.HiddenUserServer), false, nil
	}
	return jid, false, nil
}
func (f *fakeListBackend) readLists(_ context.Context) ([]chatList, error) { return f.lists, f.readErr }
func (f *fakeListBackend) send(_ context.Context, p appstate.PatchInfo) error {
	f.sent = append(f.sent, p)
	if f.sendErr != nil || f.ignore {
		return f.sendErr
	}
	for _, m := range p.Mutations {
		if a := m.Value.GetLabelEditAction(); a != nil && !a.GetDeleted() {
			f.lists = append(f.lists, chatList{id: m.Index[1], name: a.GetName(), kind: a.GetType(), chats: map[string]bool{}})
		}
		for i := range f.lists {
			if f.lists[i].id != m.Index[1] {
				continue
			}
			if a := m.Value.GetLabelEditAction(); a != nil {
				f.lists[i].deleted = a.GetDeleted()
			} else {
				f.lists[i].chats[m.Index[2]] = m.Value.GetLabelAssociationAction().GetLabeled()
			}
		}
	}
	return nil
}

func ordersList(chats ...string) chatList {
	l := chatList{id: "7", name: "Orders", chats: map[string]bool{}}
	for _, c := range chats {
		l.chats[c] = true
	}
	return l
}

func TestListChangeAddsTheChatUnderItsHiddenID(t *testing.T) {
	b := &fakeListBackend{lists: []chatList{{id: "1", name: "Family", chats: map[string]bool{}}, ordersList()}}
	if err := changeList(context.Background(), b, listChange{"add", "orders", listTestChat}); err != nil {
		t.Fatal(err)
	}
	if len(b.sent) != 1 || len(b.sent[0].Mutations) != 1 {
		t.Fatalf("sent %v", b.sent)
	}
	m := b.sent[0].Mutations[0]
	if m.Index[0] != "label_jid" || m.Index[1] != "7" || m.Index[2] != "555@lid" || !m.Value.GetLabelAssociationAction().GetLabeled() {
		t.Errorf("index %v, value %v", m.Index, m.Value)
	}
}

func TestListChangeRemovesTheChatUnderTheIDTheListUses(t *testing.T) {
	b := &fakeListBackend{lists: []chatList{ordersList(listTestChat)}}
	if err := changeList(context.Background(), b, listChange{"remove", "Orders", listTestChat}); err != nil {
		t.Fatal(err)
	}
	m := b.sent[0].Mutations[0]
	if m.Index[2] != listTestChat || m.Value.GetLabelAssociationAction().GetLabeled() {
		t.Errorf("index %v, value %v", m.Index, m.Value)
	}
}

func TestListChangeRefusals(t *testing.T) {
	deleted := ordersList()
	deleted.deleted = true
	for _, tc := range []struct {
		name   string
		lists  []chatList
		change listChange
	}{
		{"unknown action", []chatList{ordersList()}, listChange{"clear", "Orders", listTestChat}},
		{"no list name", []chatList{ordersList()}, listChange{"add", "", listTestChat}},
		{"list does not exist", []chatList{ordersList()}, listChange{"add", "Shops", listTestChat}},
		{"list was deleted", []chatList{deleted}, listChange{"add", "Orders", listTestChat}},
		{"two lists with that name", []chatList{ordersList(), ordersList()}, listChange{"add", "Orders", listTestChat}},
		{"group", []chatList{ordersList()}, listChange{"add", "Orders", "123@g.us"}},
		{"status", []chatList{ordersList()}, listChange{"add", "Orders", "status@broadcast"}},
		{"no chat", []chatList{ordersList()}, listChange{"add", "Orders", ""}},
		{"already in the list", []chatList{ordersList(listTestChat)}, listChange{"add", "Orders", listTestChat}},
		{"not in the list", []chatList{ordersList()}, listChange{"remove", "Orders", listTestChat}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			b := &fakeListBackend{lists: tc.lists}
			if err := changeList(context.Background(), b, tc.change); err == nil || len(b.sent) != 0 {
				t.Errorf("err %v, sent %d", err, len(b.sent))
			}
		})
	}
}

func TestListChangeReportsFailures(t *testing.T) {
	boom := errors.New("boom")
	for name, b := range map[string]*fakeListBackend{
		"read":       {lists: []chatList{ordersList()}, readErr: boom},
		"send":       {lists: []chatList{ordersList()}, sendErr: boom},
		"not stored": {lists: []chatList{ordersList()}, ignore: true},
	} {
		if err := changeList(context.Background(), b, listChange{"add", "Orders", listTestChat}); err == nil {
			t.Errorf("%s: no error", name)
		}
	}
}

func TestListChangeIsOffByDefault(t *testing.T) {
	t.Setenv(listActionEnv, "")
	t.Setenv(listNameEnv, "Orders")
	t.Setenv(listChatEnv, listTestChat)
	if _, on := listChangeFromEnv(); on {
		t.Error("on without an action")
	}
	t.Setenv(listActionEnv, "add")
	if c, on := listChangeFromEnv(); !on || c != (listChange{"add", "Orders", listTestChat}) {
		t.Errorf("on %v, change %v", on, c)
	}
}

func TestListChangeNamesTheListsItFound(t *testing.T) {
	deleted := chatList{id: "9", name: "Old", deleted: true}
	b := &fakeListBackend{lists: []chatList{{id: "1", name: "Family"}, deleted}}
	err := changeList(context.Background(), b, listChange{"add", "Orders", listTestChat})
	if err == nil || !strings.Contains(err.Error(), `"Family"`) || strings.Contains(err.Error(), "Old") {
		t.Errorf("err %v", err)
	}
}

func TestListCreateMakesACustomListWithTheChatInIt(t *testing.T) {
	b := &fakeListBackend{lists: []chatList{
		{id: "8", name: "Groups", kind: waSyncAction.LabelEditAction_GROUPS},
		{id: "12", name: "Orders", deleted: true, order: 6}, // a deleted ID is not used again
	}}
	if err := changeList(context.Background(), b, listChange{"create", "Orders", listTestChat}); err != nil {
		t.Fatal(err)
	}
	if len(b.sent) != 1 || len(b.sent[0].Mutations) != 2 {
		t.Fatalf("sent %v", b.sent)
	}
	edit, chat := b.sent[0].Mutations[0], b.sent[0].Mutations[1]
	a := edit.Value.GetLabelEditAction()
	if edit.Index[0] != "label_edit" || edit.Index[1] != "13" || a.GetName() != "Orders" || a.GetDeleted() ||
		!a.GetIsActive() || a.GetOrderIndex() != 7 || a.GetType() != waSyncAction.LabelEditAction_CUSTOM {
		t.Errorf("index %v, value %v", edit.Index, a)
	}
	if chat.Index[0] != "label_jid" || chat.Index[1] != "13" || chat.Index[2] != "555@lid" || !chat.Value.GetLabelAssociationAction().GetLabeled() {
		t.Errorf("index %v, value %v", chat.Index, chat.Value)
	}
}

func TestListCreateRefusesANameInUse(t *testing.T) {
	b := &fakeListBackend{lists: []chatList{{id: "8", name: "\u200eGroups"}}}
	if err := changeList(context.Background(), b, listChange{"create", "groups", listTestChat}); err == nil || len(b.sent) != 0 {
		t.Errorf("err %v, sent %d", err, len(b.sent))
	}
}

func TestListDelete(t *testing.T) {
	custom, builtIn := ordersList(), ordersList()
	custom.kind, builtIn.kind = waSyncAction.LabelEditAction_CUSTOM, waSyncAction.LabelEditAction_GROUPS
	b := &fakeListBackend{lists: []chatList{custom}}
	if err := changeList(context.Background(), b, listChange{"delete", "Orders", ""}); err != nil {
		t.Fatal(err)
	}
	if m := b.sent[0].Mutations[0]; m.Index[1] != "7" || !m.Value.GetLabelEditAction().GetDeleted() {
		t.Errorf("index %v, value %v", m.Index, m.Value)
	}
	b = &fakeListBackend{lists: []chatList{builtIn}}
	if err := changeList(context.Background(), b, listChange{"delete", "Orders", ""}); err == nil || len(b.sent) != 0 {
		t.Errorf("built-in list: err %v, sent %d", err, len(b.sent))
	}
}

func manyChats(n int) []string {
	var out []string
	for i := range n {
		out = append(out, fmt.Sprintf("91990000%04d@s.whatsapp.net", i))
	}
	return out
}

func TestFillMakesMissingListsAndAddsOnlyWhatIsMissing(t *testing.T) {
	b := &fakeListBackend{lists: []chatList{ordersList("555@lid")}}
	var waits int
	plan := []plannedList{
		{Name: "Orders", Chats: []string{listTestChat, "919700000001@s.whatsapp.net"}},
		{Name: "Unknown", Chats: append(manyChats(fillBatch+1), ownTestChat)},
	}
	added, err := fillLists(context.Background(), b, plan, func(time.Duration) { waits++ })
	if err != nil {
		t.Fatal(err)
	}
	if added != fillBatch+2 || len(b.sent) != 3 || waits != 2 {
		t.Errorf("added %d, sent %d, waits %d", added, len(b.sent), waits)
	}
	if len(b.sent[0].Mutations) != 1 || b.sent[0].Mutations[0].Index[2] != "919700000001@s.whatsapp.net" {
		t.Errorf("first change %v", b.sent[0].Mutations)
	}
	unknown, err := findList(b.lists, "Unknown")
	if err != nil || len(unknown.chats) != fillBatch+1 {
		t.Errorf("err %v, chats %d", err, len(unknown.chats))
	}
	if again, err := fillLists(context.Background(), b, plan, func(time.Duration) {}); again != 0 || err != nil {
		t.Errorf("second run added %d, err %v", again, err)
	}
}

func TestFillSendsNothingForABadPlan(t *testing.T) {
	for name, plan := range map[string][]plannedList{
		"empty":           nil,
		"no name":         {{Name: " ", Chats: manyChats(1)}},
		"built-in list":   {{Name: "Groups", Chats: manyChats(1)}},
		"group":           {{Name: "Orders", Chats: []string{"123@g.us"}}},
		"in two lists":    {{Name: "Orders", Chats: manyChats(1)}, {Name: "Saved", Chats: manyChats(1)}},
		"same list twice": {{Name: "Orders", Chats: manyChats(1)}, {Name: "orders", Chats: []string{listTestChat}}},
	} {
		b := &fakeListBackend{lists: []chatList{{id: "8", name: "\u200eGroups", kind: waSyncAction.LabelEditAction_GROUPS}}}
		if _, err := fillLists(context.Background(), b, plan, func(time.Duration) {}); err == nil || len(b.sent) != 0 {
			t.Errorf("%s: err %v, sent %d", name, err, len(b.sent))
		}
	}
}

func TestFillCountsAChatWithTwoIDsOnce(t *testing.T) {
	b := &fakeListBackend{lists: []chatList{ordersList()}}
	plan := []plannedList{{Name: "Orders", Chats: []string{listTestChat, "555@lid"}}}
	if added, err := fillLists(context.Background(), b, plan, func(time.Duration) {}); added != 1 || err != nil {
		t.Errorf("added %d, err %v", added, err)
	}
}

func TestFillStopsAtTheFirstError(t *testing.T) {
	b := &fakeListBackend{lists: []chatList{ordersList()}, sendErr: errors.New("boom")}
	plan := []plannedList{{Name: "Orders", Chats: manyChats(3 * fillBatch)}}
	if _, err := fillLists(context.Background(), b, plan, func(time.Duration) {}); err == nil || len(b.sent) != 1 {
		t.Errorf("err %v, sent %d", err, len(b.sent))
	}
	b = &fakeListBackend{lists: []chatList{ordersList()}, ignore: true}
	if _, err := fillLists(context.Background(), b, plan, func(time.Duration) {}); err == nil {
		t.Error("no error although nothing was stored")
	}
}

func TestReadPlan(t *testing.T) {
	path := filepath.Join(t.TempDir(), "plan.json")
	if err := os.WriteFile(path, []byte(`{"lists":[{"name":"Orders","chats":["`+listTestChat+`"]}]}`), 0o600); err != nil {
		t.Fatal(err)
	}
	plan, err := readPlan(path)
	if err != nil || len(plan) != 1 || plan[0].Name != "Orders" || plan[0].Chats[0] != listTestChat {
		t.Errorf("plan %v, err %v", plan, err)
	}
	if _, err := readPlan(path + ".missing"); err == nil {
		t.Error("no error for a missing file")
	}
}
