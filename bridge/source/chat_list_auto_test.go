package main

import (
	"context"
	"errors"
	"path/filepath"
	"testing"
	"time"

	waSyncAction "go.mau.fi/whatsmeow/proto/waSyncAction"
)

const otherTestChat = "919700000001@s.whatsapp.net"

func autoBackend(orders, unknown []string) *fakeListBackend {
	u := chatList{id: "11", name: "Unknown", chats: map[string]bool{}}
	for _, c := range unknown {
		u.chats[c] = true
	}
	return &fakeListBackend{lists: []chatList{ordersList(orders...), u}}
}

func auto(t *testing.T, b *fakeListBackend, state map[string]string, orders, unknown []string) (map[string]string, int, error) {
	t.Helper()
	plan := []plannedList{{Name: "Orders", Chats: orders}, {Name: "Unknown", Chats: unknown}}
	return autoLists(context.Background(), b, plan, state, func(map[string]string) error { return nil }, func(time.Duration) {})
}

func TestAutoFirstRunLearnsWhatIsThereAndAddsTheNewChat(t *testing.T) {
	b := autoBackend([]string{"555@lid"}, nil)
	state, n, err := auto(t, b, nil, []string{listTestChat}, []string{otherTestChat})
	if err != nil || n != 1 || len(b.sent) != 1 || len(b.sent[0].Mutations) != 1 {
		t.Fatalf("n %d, sent %v, err %v", n, b.sent, err)
	}
	if state["555@lid"] != "Orders" || state[otherTestChat] != "Unknown" || !b.lists[1].chats[otherTestChat] {
		t.Errorf("state %v, lists %v", state, b.lists)
	}
	if _, n, err = auto(t, b, state, []string{listTestChat}, []string{otherTestChat}); n != 0 || err != nil || len(b.sent) != 1 {
		t.Errorf("second run: n %d, err %v, sent %d", n, err, len(b.sent))
	}
}

func TestAutoMovesAChatThatBelongsElsewhereNow(t *testing.T) {
	b := autoBackend(nil, []string{otherTestChat})
	_, n, err := auto(t, b, map[string]string{otherTestChat: "Unknown"}, []string{otherTestChat}, nil)
	if err != nil || n != 1 || !b.lists[0].chats[otherTestChat] || b.lists[1].chats[otherTestChat] {
		t.Errorf("n %d, err %v, lists %v", n, err, b.lists)
	}
}

func TestAutoLeavesTheOwnersOwnChangesAlone(t *testing.T) {
	// The owner took it out of Unknown on the phone.
	b := autoBackend(nil, nil)
	if _, n, err := auto(t, b, map[string]string{otherTestChat: "Unknown"}, nil, []string{otherTestChat}); n != 0 || err != nil || len(b.sent) != 0 {
		t.Errorf("taken out: n %d, err %v", n, err)
	}
	if _, n, err := auto(t, b, map[string]string{otherTestChat: "Unknown"}, []string{otherTestChat}, nil); n != 0 || err != nil || len(b.sent) != 0 {
		t.Errorf("taken out, then the plan changed: n %d, err %v", n, err)
	}
	// The owner put a new chat into a list of their own.
	b = autoBackend(nil, nil)
	b.lists = append(b.lists, chatList{id: "20", name: "Family", kind: waSyncAction.LabelEditAction_CUSTOM, chats: map[string]bool{otherTestChat: true}})
	if _, n, err := auto(t, b, map[string]string{}, nil, []string{otherTestChat}); n != 0 || err != nil || len(b.sent) != 0 {
		t.Errorf("own list: n %d, err %v", n, err)
	}
	// The owner deleted the tab.
	b = autoBackend(nil, nil)
	b.lists[1].deleted = true
	if _, n, err := auto(t, b, map[string]string{}, nil, []string{otherTestChat}); n != 0 || err != nil || len(b.sent) != 0 {
		t.Errorf("deleted tab: n %d, err %v", n, err)
	}
}

func TestAutoStopsWhenTooManyChatsWouldMove(t *testing.T) {
	chats := manyChats(autoMaxMoves + 1)
	state := map[string]string{}
	for _, c := range chats {
		state[c] = "Orders"
	}
	b := autoBackend(chats, nil)
	if _, _, err := auto(t, b, state, nil, chats); !errors.Is(err, errAutoStop) || len(b.sent) != 0 {
		t.Errorf("err %v, sent %d", err, len(b.sent))
	}
}

func TestAutoErrors(t *testing.T) {
	b := autoBackend(nil, nil)
	b.readErr = errors.New("offline")
	if _, _, err := auto(t, b, nil, nil, []string{otherTestChat}); err == nil || errors.Is(err, errAutoStop) {
		t.Errorf("a read error is tried again later, got %v", err)
	}
	b = autoBackend(nil, nil)
	b.sendErr = errors.New("refused")
	state, _, err := auto(t, b, map[string]string{}, nil, []string{otherTestChat})
	if !errors.Is(err, errAutoStop) || len(state) != 0 {
		t.Errorf("a refused change stops it, got %v, state %v", err, state)
	}
	if _, _, err := auto(t, autoBackend(nil, nil), nil, nil, []string{"123@g.us"}); !errors.Is(err, errAutoStop) {
		t.Errorf("a group in the plan stops it, got %v", err)
	}
}

func TestAutoStateFile(t *testing.T) {
	path := filepath.Join(t.TempDir(), "state.json")
	if state, err := loadListState(path); state != nil || err != nil {
		t.Errorf("missing file: %v, %v", state, err)
	}
	if err := saveListState(path, map[string]string{"a": "Orders"}); err != nil {
		t.Fatal(err)
	}
	if state, err := loadListState(path); err != nil || state["a"] != "Orders" {
		t.Errorf("state %v, err %v", state, err)
	}
}

func TestAutoIsOffByDefaultAndWhileDeleting(t *testing.T) {
	for _, tc := range []struct {
		auto, del string
		want      bool
	}{{"", "", false}, {"false", "", false}, {"true", "", true}, {"true", "true", false}} {
		t.Setenv(listAutoEnv, tc.auto)
		t.Setenv(allowDeleteEnv, tc.del)
		if listAutoEnabled() != tc.want {
			t.Errorf("%+v", tc)
		}
	}
}
