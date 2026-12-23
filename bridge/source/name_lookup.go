package main

import (
	"context"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/types"
	waLog "go.mau.fi/whatsmeow/util/log"
)

// nameLookupLimit caps how many chats one bridge run asks WhatsApp about.
const nameLookupLimit = 50

// chatsWithoutMessages returns one-to-one phone chats that hold no stored message,
// newest row first. An ad in a format older builds dropped leaves such a chat.
func (store *MessageStore) chatsWithoutMessages() ([]types.JID, error) {
	rows, err := store.db.Query(`SELECT jid FROM chats c
		WHERE jid LIKE '%@s.whatsapp.net'
		AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.chat_jid = c.jid)
		ORDER BY rowid DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []types.JID
	for rows.Next() {
		var raw string
		if err := rows.Scan(&raw); err != nil {
			return nil, err
		}
		jid, err := types.ParseJID(raw)
		if err != nil {
			return nil, err
		}
		out = append(out, jid)
	}
	return out, rows.Err()
}

// lookUpBusinessNames asks WhatsApp who the nameless, empty chats are. It is one
// profile query to the server: nothing is sent to the other people and nothing is
// marked read. whatsmeow saves the verified names it gets in its contacts table.
func lookUpBusinessNames(ctx context.Context, client *whatsmeow.Client, messageStore *MessageStore, logger waLog.Logger) {
	chats, err := messageStore.chatsWithoutMessages()
	if err != nil {
		logger.Errorf("Name lookup: failed to list chats: %v", err)
		return
	}
	var ask []types.JID
	for _, jid := range chats {
		if len(ask) == nameLookupLimit {
			break
		}
		if !isSelfUser(client, jid.User) && lookupLocalContactName(client, messageStore, jid.String(), logger) == "" {
			ask = append(ask, jid)
		}
	}
	if len(ask) == 0 {
		return
	}
	ctx, cancel := context.WithTimeout(ctx, time.Minute)
	defer cancel()
	infos, err := client.GetUserInfo(ctx, ask)
	if err != nil {
		logger.Errorf("Name lookup: WhatsApp query failed: %v", err)
		return
	}
	named := 0
	for _, info := range infos {
		if info.VerifiedName != nil {
			named++
		}
	}
	logger.Infof("Name lookup: asked about %d chats, %d are named businesses", len(ask), named)
}
