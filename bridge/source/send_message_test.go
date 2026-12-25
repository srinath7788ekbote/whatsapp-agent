package main

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"go.mau.fi/whatsmeow/types"
)

type fakeSendBackend struct {
	unsaved bool
	fail    error
	path    string
	sent    []string
	left    bool // the approval still existed while sending
}

func (f *fakeSendBackend) ready() error { return nil }
func (f *fakeSendBackend) resolve(_ context.Context, jid types.JID) (types.JID, bool, error) {
	if jid.String() == ownTestChat {
		return types.EmptyJID, false, errOwnChat
	}
	return jid, !f.unsaved, nil
}
func (f *fakeSendBackend) deliver(to types.JID, text string) error {
	_, err := os.Stat(f.path)
	f.left = err == nil
	f.sent = append(f.sent, to.String()+"|"+text)
	return f.fail
}

func approve(t *testing.T, to, text string, at time.Time) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), "send-approved.json")
	data, err := json.Marshal(approvedMessage{to, text, at.Unix()})
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, data, 0o600); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestApprovedMessageIsSentExactlyOnce(t *testing.T) {
	now := time.Now()
	path := approve(t, listTestChat, "hi ❤️\nsecond line", now)
	b := &fakeSendBackend{path: path}
	if err := sendApproved(context.Background(), b, path, now); err != nil {
		t.Fatal(err)
	}
	if err := sendApproved(context.Background(), b, path, now); err == nil {
		t.Fatal("the same approval worked twice")
	}
	if len(b.sent) != 1 || b.sent[0] != listTestChat+"|hi ❤️\nsecond line" {
		t.Fatalf("sent %q", b.sent)
	}
	if b.left {
		t.Fatal("the approval must be gone before the message leaves")
	}
}

func TestAnUnclearResultIsNotTriedAgain(t *testing.T) {
	now := time.Now()
	path := approve(t, listTestChat, "hi", now)
	b := &fakeSendBackend{path: path, fail: errors.New("timed out")}
	err := sendApproved(context.Background(), b, path, now)
	if err == nil || !strings.Contains(err.Error(), "check the phone") {
		t.Fatalf("got %v", err)
	}
	if _, err := os.Stat(path); !os.IsNotExist(err) {
		t.Fatal("the approval is still there")
	}
}

func TestWhatMayNotBeSent(t *testing.T) {
	now := time.Now()
	for name, tc := range map[string]struct {
		to, text string
		at       time.Time
		unsaved  bool
	}{
		"not saved":   {listTestChat, "hi", now, true},
		"group":       {"123-456@g.us", "hi", now, false},
		"status":      {"status@broadcast", "hi", now, false},
		"channel":     {"123@newsletter", "hi", now, false},
		"own chat":    {ownTestChat, "hi", now, false},
		"no person":   {"", "hi", now, false},
		"empty":       {listTestChat, " \n", now, false},
		"too long":    {listTestChat, strings.Repeat("x", maxSendRunes+1), now, false},
		"old":         {listTestChat, "hi", now.Add(-approvalLasts - time.Second), false},
		"from future": {listTestChat, "hi", now.Add(time.Hour), false},
	} {
		t.Run(name, func(t *testing.T) {
			path := approve(t, tc.to, tc.text, tc.at)
			b := &fakeSendBackend{path: path, unsaved: tc.unsaved}
			if err := sendApproved(context.Background(), b, path, now); err == nil || len(b.sent) > 0 {
				t.Fatalf("err %v, sent %q", err, b.sent)
			}
		})
	}
}

func TestSendModeOpensNoRoute(t *testing.T) {
	t.Setenv(sendFileEnv, "anything.json")
	for _, route := range []string{"/api/send", "/api/send-text", "/api/send-message"} {
		if readOnlyRouteAllowed(httptest.NewRequest(http.MethodPost, route, nil)) {
			t.Fatalf("%s is open", route)
		}
	}
}

func TestNothingRunsWithoutSendMode(t *testing.T) {
	t.Setenv(sendFileEnv, "")
	runApprovedSend(nil, nil, nil, func() { t.Fatal("stopped a normal bridge") })
}
