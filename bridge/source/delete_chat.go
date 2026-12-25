package main

// Chat deletion (whatsapp-agent fork, Phase 2).
//
// POST /api/delete-chat removes one chat from the owner's own WhatsApp, the
// same way a linked desktop app does: an app-state change that the phone then
// applies. Nothing is sent to the contact.
//
// The route is off unless WHATSAPP_ALLOW_DELETE=true is set when the bridge
// starts (run-bridge.ps1 -AllowDelete). Even then it refuses groups, saved
// contacts, chats that changed after the caller looked at them, and more than
// deleteBurst chats per deleteWindow.
//
// The owner can name single chats in WHATSAPP_DELETE_EXCEPTIONS (run-bridge.ps1
// -DeleteExceptions) for one bridge run. Only those may be a saved contact or a
// group. A group is left first, because new messages would bring it back.

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"os"
	"strings"
	"sync"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/appstate"
	waCommon "go.mau.fi/whatsmeow/proto/waCommon"
	waSyncAction "go.mau.fi/whatsmeow/proto/waSyncAction"
	"go.mau.fi/whatsmeow/types"
	"google.golang.org/protobuf/proto"
)

const (
	deleteChatRoute = "/api/delete-chat"
	allowDeleteEnv  = "WHATSAPP_ALLOW_DELETE"
	exceptionsEnv   = "WHATSAPP_DELETE_EXCEPTIONS"
	deleteBurst     = 5
	deleteWindow    = 55 * time.Second
)

// deleteChatEnabled reports whether the owner started the bridge with deletion on.
func deleteChatEnabled() bool {
	return strings.EqualFold(strings.TrimSpace(os.Getenv(allowDeleteEnv)), "true")
}

// deleteException reports whether the owner named exactly this chat for this run.
func deleteException(jid types.JID) bool {
	for _, item := range strings.Split(os.Getenv(exceptionsEnv), ",") {
		if item = strings.TrimSpace(item); item != "" && item == jid.String() {
			return true
		}
	}
	return false
}

// DeleteChatRequest is the JSON body of POST /api/delete-chat. LastMessageID is
// the newest message the caller saw; it is empty only for a chat with no
// stored messages.
type DeleteChatRequest struct {
	ChatJID       string `json:"chat_jid"`
	LastMessageID string `json:"last_message_id"`
}

var errOwnChat = errors.New("this is your own chat")

// deleteLimiter allows burst calls per rolling window.
type deleteLimiter struct {
	mu   sync.Mutex
	past []time.Time
}

func (l *deleteLimiter) allow(now time.Time) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	recent := l.past[:0]
	for _, t := range l.past {
		if now.Sub(t) < deleteWindow {
			recent = append(recent, t)
		}
	}
	l.past = recent
	if len(l.past) >= deleteBurst {
		return false
	}
	l.past = append(l.past, now)
	return true
}

// Package level, because the mux is rebuilt when the client is replaced.
var chatDeleteLimiter = &deleteLimiter{}

// chatDeleteBackend is the part of the WhatsApp client the handler needs.
type chatDeleteBackend interface {
	ready() error
	// resolve returns the JID the phone uses for the chat and whether the
	// person is saved in the owner's contacts.
	resolve(ctx context.Context, jid types.JID) (target types.JID, saved bool, err error)
	leaveGroup(ctx context.Context, jid types.JID) error
	send(ctx context.Context, patch appstate.PatchInfo) error
}

type whatsmeowDeleteBackend struct{ client *whatsmeow.Client }

func (b whatsmeowDeleteBackend) ready() error {
	if b.client == nil || !b.client.IsConnected() {
		return errors.New("not connected to WhatsApp")
	}
	if b.client.Store == nil || b.client.Store.ID == nil {
		return errors.New("client is not paired")
	}
	return nil
}

func (b whatsmeowDeleteBackend) resolve(ctx context.Context, jid types.JID) (types.JID, bool, error) {
	var other types.JID
	var err error
	saved := false
	if jid.Server == types.HiddenUserServer {
		other, err = b.client.Store.LIDs.GetPNForLID(ctx, jid)
	} else {
		other, err = b.client.Store.LIDs.GetLIDForPN(ctx, jid)
	}
	if err != nil {
		return types.EmptyJID, false, fmt.Errorf("look up the other id: %w", err)
	}
	for _, id := range []types.JID{jid, other} {
		if id.IsEmpty() {
			continue
		}
		if id.User == b.client.Store.ID.User || id.User == b.client.Store.LID.User {
			return types.EmptyJID, false, errOwnChat
		}
		contact, err := b.client.Store.Contacts.GetContact(ctx, id)
		if err != nil {
			return types.EmptyJID, false, fmt.Errorf("look up contact: %w", err)
		}
		saved = saved || contact.FullName != "" || contact.FirstName != ""
	}
	// Phones index chats by the hidden id (LID) when one is known.
	if other.Server == types.HiddenUserServer {
		return other, saved, nil
	}
	return jid, saved, nil
}

func (b whatsmeowDeleteBackend) leaveGroup(ctx context.Context, jid types.JID) error {
	return b.client.LeaveGroup(ctx, jid)
}

func (b whatsmeowDeleteBackend) send(ctx context.Context, patch appstate.PatchInfo) error {
	return b.client.SendAppState(ctx, patch)
}

// newestStoredMessage returns the latest stored message of a chat, or
// sql.ErrNoRows when there is none.
func newestStoredMessage(store *MessageStore, chatJID string) (id string, fromMe bool, ts time.Time, err error) {
	var rawTS any
	err = store.db.QueryRow(
		`SELECT id, is_from_me, timestamp
		   FROM messages
		  WHERE chat_jid = ?
		  ORDER BY timestamp DESC, id DESC
		  LIMIT 1`,
		chatJID,
	).Scan(&id, &fromMe, &rawTS)
	if err != nil {
		return "", false, time.Time{}, err
	}
	return id, fromMe, anchorTime(rawTS), nil
}

// deleteRange describes everything the owner's phone is known to have in a chat.
// The phone keeps the chat when the range misses something, so it ends at the
// phone's own last activity (which can be an item the bridge never stored) and
// names every stored message of the newest second.
func deleteRange(store *MessageStore, chatJID string, target types.JID, newest time.Time) (*waSyncAction.SyncActionMessageRange, error) {
	end := newest.Unix()
	var hasHistory bool
	if err := store.db.QueryRow(`SELECT EXISTS (SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'history_unread')`).Scan(&hasHistory); err != nil {
		return nil, err
	}
	if hasHistory {
		var reported int64
		err := store.db.QueryRow(`SELECT last_message_ts FROM history_unread WHERE chat_jid = ?`, chatJID).Scan(&reported)
		if err != nil && !errors.Is(err, sql.ErrNoRows) {
			return nil, err
		}
		end = max(end, reported)
	}

	rows, err := store.db.Query(`SELECT id, is_from_me, timestamp FROM messages WHERE chat_jid = ? ORDER BY timestamp DESC, id DESC LIMIT 50`, chatJID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	rng := &waSyncAction.SyncActionMessageRange{LastMessageTimestamp: proto.Int64(end)}
	for rows.Next() {
		var id string
		var fromMe bool
		var rawTS any
		if err := rows.Scan(&id, &fromMe, &rawTS); err != nil {
			return nil, err
		}
		if anchorTime(rawTS).Unix() != newest.Unix() {
			break
		}
		rng.Messages = append(rng.Messages, &waSyncAction.SyncActionMessage{
			Key: &waCommon.MessageKey{
				RemoteJID: proto.String(target.String()),
				FromMe:    proto.Bool(fromMe),
				ID:        proto.String(id),
			},
			Timestamp: proto.Int64(newest.Unix()),
		})
	}
	return rng, rows.Err()
}

func handleDeleteChat(backend chatDeleteBackend, store *MessageStore, limiter *deleteLimiter) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		reply := func(status int, msg string) {
			w.Header().Set("Content-Type", "application/json")
			w.WriteHeader(status)
			_ = json.NewEncoder(w).Encode(SendMessageResponse{Success: status == http.StatusOK, Message: msg})
		}
		if !deleteChatEnabled() {
			reply(http.StatusForbidden, "chat deletion is off")
			return
		}
		if r.Method != http.MethodPost {
			reply(http.StatusMethodNotAllowed, "method not allowed")
			return
		}
		var req DeleteChatRequest
		dec := json.NewDecoder(http.MaxBytesReader(w, r.Body, 4096))
		dec.DisallowUnknownFields()
		if err := dec.Decode(&req); err != nil {
			reply(http.StatusBadRequest, "invalid request")
			return
		}
		jid, err := types.ParseJID(req.ChatJID)
		if err != nil || jid.User == "" || jid.Device != 0 ||
			(jid.Server != types.DefaultUserServer && jid.Server != types.HiddenUserServer &&
				jid.Server != types.GroupServer) {
			reply(http.StatusBadRequest, "only one-to-one chats can be deleted")
			return
		}
		exception, group := deleteException(jid), jid.Server == types.GroupServer
		if group && !exception {
			reply(http.StatusBadRequest, "only one-to-one chats can be deleted")
			return
		}
		if err := backend.ready(); err != nil {
			reply(http.StatusServiceUnavailable, err.Error())
			return
		}

		id, _, ts, err := newestStoredMessage(store, req.ChatJID)
		if err != nil && !errors.Is(err, sql.ErrNoRows) {
			reply(http.StatusInternalServerError, "could not read the chat")
			return
		}
		if id != req.LastMessageID {
			reply(http.StatusConflict, "the chat changed since it was approved")
			return
		}
		if id != "" && ts.IsZero() {
			reply(http.StatusInternalServerError, "could not read the time of the last message")
			return
		}

		target, saved := jid, false
		if !group {
			if target, saved, err = backend.resolve(r.Context(), jid); err != nil {
				reply(http.StatusInternalServerError, err.Error())
				return
			}
		}
		if saved && !exception {
			reply(http.StatusForbidden, "saved contacts are never deleted")
			return
		}
		if !limiter.allow(time.Now()) {
			reply(http.StatusTooManyRequests, "too many deletions; wait a minute")
			return
		}

		// Without a known message, and for a group (leaving adds a newer notice),
		// the patch covers everything up to now.
		patch := appstate.BuildDeleteChat(target, time.Time{}, nil, false)
		if group {
			if err := backend.leaveGroup(r.Context(), jid); err != nil {
				reply(http.StatusBadGateway, fmt.Sprintf("could not leave the group: %v", err))
				return
			}
		} else if id != "" {
			rng, err := deleteRange(store, req.ChatJID, target, ts)
			if err != nil {
				reply(http.StatusInternalServerError, "could not read the chat")
				return
			}
			patch.Mutations[0].Value.DeleteChatAction.MessageRange = rng
		}
		if err := backend.send(r.Context(), patch); err != nil {
			fmt.Printf("delete-chat failed: %v\n", err)
			reply(http.StatusBadGateway, fmt.Sprintf("WhatsApp refused the change: %v", err))
			return
		}
		fmt.Println("delete-chat: one chat deleted")
		reply(http.StatusOK, "deleted")
	}
}

// registerDeleteEndpoint wires POST /api/delete-chat onto an existing mux.
func registerDeleteEndpoint(mux *http.ServeMux, auth func(http.HandlerFunc) http.HandlerFunc, client *whatsmeow.Client, store *MessageStore) {
	mux.HandleFunc(deleteChatRoute, auth(handleDeleteChat(whatsmeowDeleteBackend{client}, store, chatDeleteLimiter)))
}
