package main

import "testing"

func TestChatsWithoutMessages(t *testing.T) {
	ms := newTestMessageStore(t)
	for _, q := range []string{
		`INSERT INTO chats (jid) VALUES ('911111111111@s.whatsapp.net'), ('912222222222@s.whatsapp.net'),
			('120363000000000000@g.us'), ('333333333333333@lid')`,
		`INSERT INTO messages (id, chat_jid, content) VALUES ('m1', '912222222222@s.whatsapp.net', 'hi')`,
	} {
		if _, err := ms.db.Exec(q); err != nil {
			t.Fatal(err)
		}
	}
	got, err := ms.chatsWithoutMessages()
	if err != nil {
		t.Fatal(err)
	}
	if len(got) != 1 || got[0].String() != "911111111111@s.whatsapp.net" {
		t.Fatalf("got %v, want only the empty one-to-one chat", got)
	}
}
