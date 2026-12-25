package main

// One approved text message (whatsapp-agent fork).
//
// The owner approves one person and one exact text. whatsapp-agent writes both to
// a file, and the bridge, started with run-bridge.ps1 -SendApproved, sends it once
// and stops. The file is removed before the message leaves, so a restart or a
// reconnect can never send it again, and it is worth nothing after five minutes.
//
// There is no HTTP route for it, so nothing that talks to a running bridge can
// use it, and /api/send stays blocked (readonly_guard.go). Only text, and only to
// a person who is saved in the owner's contacts: no groups, broadcasts or channels.

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"strings"
	"time"
	"unicode/utf8"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/types"
	waLog "go.mau.fi/whatsmeow/util/log"
)

const (
	sendFileEnv     = "WHATSAPP_SEND_FILE"
	approvalLasts   = 5 * time.Minute
	maxSendRunes    = 1000
	sendConnectWait = 90 * time.Second
	sendSettle      = 5 * time.Second
)

// approvedMessage is what the owner said yes to.
type approvedMessage struct {
	To         string `json:"to"`
	Text       string `json:"text"`
	ApprovedAt int64  `json:"approved_at"`
}

// sendBackend is the part of the WhatsApp client that sending needs.
type sendBackend interface {
	ready() error
	resolve(ctx context.Context, jid types.JID) (target types.JID, saved bool, err error)
	deliver(to types.JID, text string) error
}

type whatsmeowSendBackend struct {
	whatsmeowDeleteBackend
	store *MessageStore
}

func (b whatsmeowSendBackend) deliver(to types.JID, text string) error {
	if ok, message := sendWhatsAppMessage(b.client, b.store, to.String(), text, "", "", "", "", nil); !ok {
		return errors.New(message)
	}
	return nil
}

// takeApproved reads the approval and removes it, so that it works only once.
func takeApproved(path string, now time.Time) (approvedMessage, error) {
	var m approvedMessage
	data, err := os.ReadFile(path)
	if err != nil {
		return m, fmt.Errorf("no approved message: %w", err)
	}
	if err := os.Remove(path); err != nil {
		return m, fmt.Errorf("could not use up the approval: %w", err)
	}
	if err := json.Unmarshal(data, &m); err != nil {
		return m, fmt.Errorf("could not read the approval: %w", err)
	}
	age := now.Sub(time.Unix(m.ApprovedAt, 0))
	if age > approvalLasts || age < -time.Minute {
		return m, errors.New("the approval is too old")
	}
	if strings.TrimSpace(m.Text) == "" || utf8.RuneCountInString(m.Text) > maxSendRunes {
		return m, fmt.Errorf("the text must have 1 to %d characters", maxSendRunes)
	}
	return m, nil
}

// sendApproved sends the one approved message to a saved contact.
func sendApproved(ctx context.Context, b sendBackend, path string, now time.Time) error {
	m, err := takeApproved(path, now)
	if err != nil {
		return err
	}
	jid, err := oneToOne(m.To)
	if err != nil {
		return err
	}
	_, saved, err := b.resolve(ctx, jid)
	if err != nil {
		return err
	}
	if !saved {
		return errors.New("only a saved contact can get a message")
	}
	if err := b.deliver(jid, m.Text); err != nil {
		return fmt.Errorf("not confirmed, check the phone before trying again: %w", err)
	}
	return nil
}

// runApprovedSend sends the message the owner started the bridge for, once, and
// then stops the bridge. It does nothing without -SendApproved.
func runApprovedSend(client *whatsmeow.Client, store *MessageStore, logger waLog.Logger, stop func()) {
	path := strings.TrimSpace(os.Getenv(sendFileEnv))
	if path == "" {
		return
	}
	defer stop()
	if deleteChatEnabled() {
		logger.Errorf("SEND FAILED: not together with deleting")
		return
	}
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Minute)
	defer cancel()
	b := whatsmeowSendBackend{whatsmeowDeleteBackend{client}, store}
	for start := time.Now(); b.ready() != nil; time.Sleep(time.Second) {
		if time.Since(start) > sendConnectWait {
			logger.Errorf("SEND FAILED: %v", b.ready())
			return
		}
	}
	time.Sleep(sendSettle)
	if err := sendApproved(ctx, b, path, time.Now()); err != nil {
		logger.Errorf("SEND FAILED: %v", err)
		return
	}
	logger.Infof("SEND DONE: WhatsApp accepted one message")
}
