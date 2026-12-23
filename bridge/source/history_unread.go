package main

import (
	waProto "go.mau.fi/whatsmeow/binary/proto"
)

// SaveHistoryUnread records how many unread messages the phone reported for a chat
// at link time, also for chats whose messages the bridge could not store. Chunks
// that say nothing about unread state are ignored, so they cannot reset it.
func (store *MessageStore) SaveHistoryUnread(chatJID, name string, c *waProto.Conversation) error {
	if c.UnreadCount == nil && c.MarkedAsUnread == nil {
		return nil
	}
	if _, err := store.db.Exec(`CREATE TABLE IF NOT EXISTS history_unread (
		chat_jid TEXT PRIMARY KEY,
		name TEXT,
		unread_count INTEGER NOT NULL,
		marked_unread INTEGER NOT NULL,
		archived INTEGER NOT NULL,
		last_message_ts INTEGER NOT NULL,
		synced_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
	)`); err != nil {
		return err
	}
	_, err := store.db.Exec(`INSERT OR REPLACE INTO history_unread
		(chat_jid, name, unread_count, marked_unread, archived, last_message_ts) VALUES (?, ?, ?, ?, ?, ?)`,
		chatJID, name, c.GetUnreadCount(), c.GetMarkedAsUnread(), c.GetArchived(), c.GetConversationTimestamp())
	return err
}
