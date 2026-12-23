package main

import (
	"testing"
	"time"

	"google.golang.org/protobuf/proto"
)

func TestHandleHistorySync_SavesUnreadState(t *testing.T) {
	client := newTestClientWithSelf(&mockLIDStore{}, selfPhone)
	ms := newTestMessageStore(t)
	jid := phonePN.String()
	read := func() (count, marked, last int64) {
		t.Helper()
		if err := ms.db.QueryRow("SELECT unread_count, marked_unread, last_message_ts FROM history_unread WHERE chat_jid = ?", jid).
			Scan(&count, &marked, &last); err != nil {
			t.Fatal(err)
		}
		return
	}

	// A chat whose messages the bridge cannot store must still be listed.
	sync := historySyncFor(jid, historyRevokeMsg("control", "other", time.Unix(1710000000, 0)))
	c := sync.Data.Conversations[0]
	c.UnreadCount, c.MarkedAsUnread = proto.Uint32(4), proto.Bool(true)
	c.ConversationTimestamp = proto.Uint64(1710000000)
	handleHistorySync(client, ms, sync, testLogger())
	if n, m, ts := read(); n != 4 || m != 1 || ts != 1710000000 {
		t.Fatalf("got count=%d marked=%d ts=%d", n, m, ts)
	}

	// A later sparse chunk says nothing about unread, so it must not reset it.
	c.UnreadCount, c.MarkedAsUnread = nil, nil
	handleHistorySync(client, ms, sync, testLogger())
	if n, _, _ := read(); n != 4 {
		t.Fatalf("sparse chunk changed the count to %d", n)
	}
}
