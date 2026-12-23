package main

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"go.mau.fi/whatsmeow/appstate"
	waProto "go.mau.fi/whatsmeow/binary/proto"
	"go.mau.fi/whatsmeow/types"
	"google.golang.org/protobuf/proto"
)

type fakeDeleteBackend struct {
	saved   bool
	sendErr error
	sent    []appstate.PatchInfo
	left    []string
}

func (f *fakeDeleteBackend) ready() error { return nil }
func (f *fakeDeleteBackend) resolve(_ context.Context, _ types.JID) (types.JID, bool, error) {
	return types.NewJID("555", types.HiddenUserServer), f.saved, nil
}
func (f *fakeDeleteBackend) leaveGroup(_ context.Context, jid types.JID) error {
	f.left = append(f.left, jid.String())
	return nil
}
func (f *fakeDeleteBackend) send(_ context.Context, p appstate.PatchInfo) error {
	f.sent = append(f.sent, p)
	return f.sendErr
}

const deleteTestChat = "919800000001@s.whatsapp.net"

func deleteTestStore(t *testing.T) *MessageStore {
	t.Helper()
	store := newTestMessageStore(t)
	for _, m := range []struct {
		id string
		ts time.Time
	}{{"OLD", time.Unix(1000, 0)}, {"NEW", time.Unix(2000, 0)}} {
		if _, err := store.db.Exec(
			`INSERT INTO messages (id, chat_jid, sender, content, timestamp, is_from_me) VALUES (?, ?, 'x', 'hi', ?, 0)`,
			m.id, deleteTestChat, m.ts); err != nil {
			t.Fatal(err)
		}
	}
	return store
}

func postDelete(b chatDeleteBackend, s *MessageStore, l *deleteLimiter, body string) int {
	rec := httptest.NewRecorder()
	handleDeleteChat(b, s, l)(rec, httptest.NewRequest(http.MethodPost, deleteChatRoute, strings.NewReader(body)))
	return rec.Code
}

func TestDeleteChatSendsOnePatchForTheHiddenID(t *testing.T) {
	t.Setenv(allowDeleteEnv, "true")
	b := &fakeDeleteBackend{}
	code := postDelete(b, deleteTestStore(t), &deleteLimiter{}, `{"chat_jid":"`+deleteTestChat+`","last_message_id":"NEW"}`)
	if code != http.StatusOK || len(b.sent) != 1 {
		t.Fatalf("code %d, sent %d", code, len(b.sent))
	}
	m := b.sent[0].Mutations[0]
	if m.Index[0] != "deleteChat" || m.Index[1] != "555@lid" || m.Index[2] != "0" {
		t.Errorf("index %v", m.Index)
	}
	rng := m.Value.GetDeleteChatAction().GetMessageRange()
	if rng.GetLastMessageTimestamp() != 2000 || rng.GetMessages()[0].GetKey().GetID() != "NEW" {
		t.Errorf("range %v", rng)
	}
}

func TestDeleteChatEmptyChat(t *testing.T) {
	t.Setenv(allowDeleteEnv, "true")
	b := &fakeDeleteBackend{}
	if code := postDelete(b, deleteTestStore(t), &deleteLimiter{}, `{"chat_jid":"919800000002@s.whatsapp.net","last_message_id":""}`); code != http.StatusOK || len(b.sent) != 1 {
		t.Fatalf("code %d, sent %d", code, len(b.sent))
	}
}

func TestDeleteChatRefusals(t *testing.T) {
	good := `{"chat_jid":"` + deleteTestChat + `","last_message_id":"NEW"}`
	cases := []struct {
		name, env, body string
		saved           bool
		want            int
	}{
		{"off by default", "", good, false, http.StatusForbidden},
		{"saved contact", "true", good, true, http.StatusForbidden},
		{"new message arrived", "true", `{"chat_jid":"` + deleteTestChat + `","last_message_id":"OLD"}`, false, http.StatusConflict},
		{"claimed empty but is not", "true", `{"chat_jid":"` + deleteTestChat + `","last_message_id":""}`, false, http.StatusConflict},
		{"group", "true", `{"chat_jid":"123@g.us","last_message_id":""}`, false, http.StatusBadRequest},
		{"status", "true", `{"chat_jid":"status@broadcast","last_message_id":""}`, false, http.StatusBadRequest},
		{"no chat", "true", `{}`, false, http.StatusBadRequest},
		{"unknown field", "true", `{"chat_jid":"` + deleteTestChat + `","all":true}`, false, http.StatusBadRequest},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			t.Setenv(allowDeleteEnv, tc.env)
			b := &fakeDeleteBackend{saved: tc.saved}
			if code := postDelete(b, deleteTestStore(t), &deleteLimiter{}, tc.body); code != tc.want || len(b.sent) != 0 {
				t.Errorf("code %d want %d, sent %d", code, tc.want, len(b.sent))
			}
		})
	}
}

func TestDeleteChatExceptions(t *testing.T) {
	t.Setenv(allowDeleteEnv, "true")
	t.Setenv(exceptionsEnv, "123@g.us, "+deleteTestChat)
	store := deleteTestStore(t)

	b := &fakeDeleteBackend{saved: true}
	if code := postDelete(b, store, &deleteLimiter{}, `{"chat_jid":"`+deleteTestChat+`","last_message_id":"NEW"}`); code != http.StatusOK || len(b.sent) != 1 || len(b.left) != 0 {
		t.Errorf("named saved contact: code %d, sent %d, left %v", code, len(b.sent), b.left)
	}
	b = &fakeDeleteBackend{}
	if code := postDelete(b, store, &deleteLimiter{}, `{"chat_jid":"123@g.us","last_message_id":""}`); code != http.StatusOK || len(b.sent) != 1 || len(b.left) != 1 || b.sent[0].Mutations[0].Index[1] != "123@g.us" {
		t.Errorf("named group: code %d, sent %v, left %v", code, b.sent, b.left)
	}
	b = &fakeDeleteBackend{saved: true}
	if code := postDelete(b, store, &deleteLimiter{}, `{"chat_jid":"919800000009@s.whatsapp.net","last_message_id":""}`); code != http.StatusForbidden || len(b.sent) != 0 {
		t.Errorf("other saved contact: code %d", code)
	}
	if code := postDelete(b, store, &deleteLimiter{}, `{"chat_jid":"1234@g.us","last_message_id":""}`); code != http.StatusBadRequest || len(b.sent) != 0 || len(b.left) != 0 {
		t.Errorf("other group: code %d", code)
	}
}

func TestDeleteChatReportsWhatsAppError(t *testing.T) {
	t.Setenv(allowDeleteEnv, "true")
	b := &fakeDeleteBackend{sendErr: errors.New("boom")}
	if code := postDelete(b, deleteTestStore(t), &deleteLimiter{}, `{"chat_jid":"`+deleteTestChat+`","last_message_id":"NEW"}`); code != http.StatusBadGateway {
		t.Errorf("code %d", code)
	}
}

func TestDeleteLimiter(t *testing.T) {
	l, now := &deleteLimiter{}, time.Unix(1000, 0)
	for i := 0; i < deleteBurst; i++ {
		if !l.allow(now) {
			t.Fatal("blocked too early")
		}
	}
	if l.allow(now.Add(time.Second)) {
		t.Error("burst not limited")
	}
	if !l.allow(now.Add(deleteWindow)) {
		t.Error("window did not reset")
	}
}

func TestReadOnlyGuardDeleteRoute(t *testing.T) {
	inner := http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusOK) })
	for _, tc := range []struct {
		env, method, path string
		want              int
	}{
		{"", http.MethodPost, deleteChatRoute, http.StatusForbidden},
		{"false", http.MethodPost, deleteChatRoute, http.StatusForbidden},
		{"true", http.MethodGet, deleteChatRoute, http.StatusForbidden},
		{"true", http.MethodPost, deleteChatRoute, http.StatusOK},
		{"true", http.MethodPost, "/api/send", http.StatusForbidden},
		{"true", http.MethodPost, "/api/react", http.StatusForbidden},
		{"true", http.MethodPost, "/api/mark-read", http.StatusForbidden},
	} {
		t.Setenv(allowDeleteEnv, tc.env)
		rec := httptest.NewRecorder()
		readOnlyGuard(inner).ServeHTTP(rec, httptest.NewRequest(tc.method, tc.path, nil))
		if rec.Code != tc.want {
			t.Errorf("%+v: got %d", tc, rec.Code)
		}
	}
}

// The phone keeps a chat when the range misses something it has, so the range must
// reach the phone's own last activity and name every message of the last second.
func TestDeleteChatCoversWhatThePhoneReported(t *testing.T) {
	t.Setenv(allowDeleteEnv, "true")
	store := deleteTestStore(t)
	if _, err := store.db.Exec(
		`INSERT INTO messages (id, chat_jid, sender, content, timestamp, is_from_me) VALUES ('ALSO', ?, 'x', 'hi', ?, 1)`,
		deleteTestChat, time.Unix(2000, 0)); err != nil {
		t.Fatal(err)
	}
	if err := store.SaveHistoryUnread(deleteTestChat, "x", &waProto.Conversation{
		UnreadCount: proto.Uint32(1), ConversationTimestamp: proto.Uint64(2300),
	}); err != nil {
		t.Fatal(err)
	}
	b := &fakeDeleteBackend{}
	if code := postDelete(b, store, &deleteLimiter{}, `{"chat_jid":"`+deleteTestChat+`","last_message_id":"NEW"}`); code != http.StatusOK {
		t.Fatalf("code %d", code)
	}
	rng := b.sent[0].Mutations[0].Value.GetDeleteChatAction().GetMessageRange()
	if rng.GetLastMessageTimestamp() != 2300 {
		t.Errorf("range ends at %d, want 2300", rng.GetLastMessageTimestamp())
	}
	got := map[string]bool{}
	for _, m := range rng.GetMessages() {
		if m.GetTimestamp() != 2000 {
			t.Errorf("message time %d, want 2000", m.GetTimestamp())
		}
		got[m.GetKey().GetID()] = m.GetKey().GetFromMe()
	}
	if fromMe, ok := got["ALSO"]; len(got) != 2 || !ok || !fromMe {
		t.Errorf("messages %v", got)
	}
}
