"""Who waits for a reply, and drafts: reads little, masks it, and never sends."""

from __future__ import annotations

import ast
import inspect
import sqlite3
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import (
    AMMA,
    BANK,
    COURIER,
    FRIEND,
    GROUP_ACTIVE,
    GROUP_SILENT,
    ME,
    PROMO_TEXT,
    RAVI_LID,
    SHOP,
    STRANGER,
)

from whatsapp_agent import cli, pending
from whatsapp_agent.cleanup import chat_id
from whatsapp_agent.store import Store

NOW = datetime(2026, 11, 2, 12, tzinfo=UTC)
LATER = "2026-11-02 09:00:00+05:30"


@pytest.fixture
def ready(cfg, capsys):
    conn = sqlite3.connect(cfg.bridge_whatsmeow_db)
    conn.execute("CREATE TABLE whatsmeow_chat_settings (chat_jid TEXT, archived INTEGER)")
    conn.execute("CREATE TABLE whatsmeow_device (jid TEXT, lid TEXT, push_name TEXT)")
    device = (ME.replace("@", ":7@"), "555000111222333:7@lid", "Asha Rao")
    conn.execute("INSERT INTO whatsmeow_device VALUES (?, ?, ?)", device)
    conn.commit()
    conn.close()
    assert cli.main(["--config", str(cfg.source_path), "run"]) == 0
    capsys.readouterr()
    return cfg


def add(cfg, jid, text, at=LATER, from_me=0, key="P1", sender=None, quoted=None):
    conn = sqlite3.connect(cfg.bridge_messages_db)
    conn.execute(
        "INSERT INTO messages (id, chat_jid, sender, content, timestamp, is_from_me, quoted_message_id)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (key, jid, sender or jid.split("@")[0], text, at, from_me, quoted),
    )
    conn.commit()
    conn.close()


def look(cfg, **kwargs):
    """The tool copies new messages itself, so the tests never call sync."""
    with Store(cfg.store_path) as store:
        found = pending.waiting(cfg, store, now=NOW, **kwargs)
    return found, {c["id"]: c for c in found["chats"]}


def test_only_people_who_wait_are_listed(ready):
    _, chats = look(ready)
    assert chats.keys() == {chat_id(j) for j in (RAVI_LID, STRANGER, FRIEND)}
    # Answered, bank, one-time code, ads, and a group that did not address the owner.
    assert not chats.keys() & {
        chat_id(j) for j in (AMMA, BANK, COURIER, SHOP, PROMO_TEXT, GROUP_ACTIVE, GROUP_SILENT)
    }
    assert chats[chat_id(RAVI_LID)]["name"] == "Ravi Kumar"
    assert chats[chat_id(RAVI_LID)]["who"] == "saved contact"
    assert chats[chat_id(STRANGER)]["who"] == "not saved"


def test_a_new_message_shows_up_and_an_answer_clears_it(ready):
    add(ready, AMMA, "Can you call the doctor?")
    assert "Can you call the doctor?" in str(look(ready)[1][chat_id(AMMA)]["text"])
    add(ready, AMMA, "Done", at="2026-11-02 09:05:00+05:30", from_me=1, key="P2")
    assert chat_id(AMMA) not in look(ready)[1]


def test_an_answer_under_the_persons_other_id_counts(ready):
    add(ready, "919800000006@s.whatsapp.net", "At home", from_me=1)
    conn = sqlite3.connect(ready.bridge_messages_db)
    conn.execute("INSERT INTO chats (jid, name) VALUES ('919800000006@s.whatsapp.net', 'Ravi')")
    conn.commit()
    conn.close()
    assert chat_id(RAVI_LID) not in look(ready)[1]


def test_old_and_archived_chats_are_left_out(ready):
    with Store(ready.store_path) as store:
        assert not pending.waiting(ready, store, now=datetime(2026, 12, 1, tzinfo=UTC))["chats"]
    conn = sqlite3.connect(ready.bridge_whatsmeow_db)
    conn.execute("INSERT INTO whatsmeow_chat_settings VALUES (?, 1)", (STRANGER,))
    conn.commit()
    conn.close()
    assert chat_id(STRANGER) not in look(ready)[1]


@pytest.mark.parametrize(
    "text",
    ["@555000111222333 are you coming?", "@919800000000 are you coming?", "asha, are you coming?"],
)
def test_a_group_shows_only_what_is_addressed_to_the_owner(ready, text):
    add(ready, GROUP_ACTIVE, "Secret plan of somebody else", key="G1", sender="919822222222")
    assert chat_id(GROUP_ACTIVE) not in look(ready)[1]
    add(ready, GROUP_ACTIVE, text, key="G2", sender="919800000006")
    group = look(ready)[1][chat_id(GROUP_ACTIVE)]
    assert group["who"] == "group" and "are you coming?" in str(group["text"])
    assert "Ravi Kumar" in str(group["text"])
    assert "Secret plan" not in str(group) and "5550001" not in str(group)


def test_a_reply_to_the_owners_message_in_a_group_counts(ready):
    add(ready, GROUP_ACTIVE, "Who has a car?", key="G1", from_me=1, at="2026-11-02 08:00:00+05:30")
    add(ready, GROUP_ACTIVE, "I do, when?", key="G2", sender="919822222222", quoted="G1")
    assert "I do, when?" in str(look(ready)[1][chat_id(GROUP_ACTIVE)]["text"])


def test_numbers_links_and_codes_stay_hidden(ready):
    add(ready, AMMA, "Call 98765 43210 or see https://example.com/x?id=9", key="A1")
    add(ready, AMMA, "the OTP is 771133, tell me", at="2026-11-02 09:01:00+05:30", key="A2")
    text = str(look(ready)[1][chat_id(AMMA)])
    assert not any(secret in text for secret in ("43210", "id=9", "771133", "tell me"))
    assert pending.HIDDEN in text


def test_a_protected_saved_contact_is_named_but_not_read(ready):
    conn = sqlite3.connect(ready.bridge_whatsmeow_db)
    conn.execute("UPDATE whatsmeow_contacts SET full_name='HDFC Bank' WHERE their_jid=?", (BANK,))
    conn.commit()
    conn.close()
    add(ready, BANK, "Please visit the branch")
    found, chats = look(ready)
    assert "HDFC Bank (02 Nov)" in found["not_read_because_protected"]
    assert chat_id(BANK) not in chats and "branch" not in str(found)


def test_a_bank_without_a_name_is_known_by_what_it_writes(ready):
    add(ready, STRANGER, "Hi", key="B0", from_me=1, at="2026-11-02 08:00:00+05:30")
    for i, text in enumerate(("Update your address on HDFC Bank ChatBanking", "Rs 5 debited")):
        add(ready, STRANGER, text, key=f"B{i + 1}")
    found, chats = look(ready)
    assert chat_id(STRANGER) not in chats and "ChatBanking" not in str(found)
    assert "(no name) (02 Nov)" in found["not_read_because_protected"]


def test_a_bank_chat_under_its_number_is_known_by_the_name_under_its_other_id(ready):
    conn = sqlite3.connect(ready.bridge_whatsmeow_db)
    conn.execute("INSERT INTO whatsmeow_lid_map VALUES ('777', ?)", (STRANGER.split("@")[0],))
    conn.execute(
        "INSERT INTO whatsmeow_contacts VALUES (?, '777@lid', NULL, NULL, 'VILLAGE BANK', NULL)",
        (ME,),
    )
    conn.commit()
    conn.close()
    found, chats = look(ready)
    assert chat_id(STRANGER) not in chats
    assert "VILLAGE BANK (01 Nov)" in found["not_read_because_protected"]


def test_a_bank_stays_closed_when_only_one_of_its_two_ids_has_the_name(ready):
    conn = sqlite3.connect(ready.bridge_whatsmeow_db)
    conn.execute(
        "UPDATE whatsmeow_contacts SET first_name=NULL, full_name=NULL, push_name=NULL "
        "WHERE their_jid='919800000006@s.whatsapp.net'"
    )
    conn.execute(
        "INSERT INTO whatsmeow_contacts VALUES (?, ?, NULL, NULL, 'VILLAGE BANK', NULL)",
        (ME, RAVI_LID),
    )
    conn.commit()
    conn.close()
    found, chats = look(ready)
    assert chat_id(RAVI_LID) not in chats
    assert "VILLAGE BANK (01 Nov)" in found["not_read_because_protected"]


def test_a_person_who_mentions_a_bank_once_is_still_read(ready):
    for i, text in enumerate(("Hello", "Is the flat free?", "I am at HDFC Bank now", "Call me")):
        add(ready, STRANGER, text, key=f"B{i}", at=f"2026-11-02 09:0{i}:00+05:30")
    assert chat_id(STRANGER) in look(ready)[1]


def test_settled_chats_come_back_only_with_a_new_message(ready):
    one = chat_id(STRANGER)
    look(ready)
    with Store(ready.store_path) as store:
        pending.settle(ready, store, one)
        with pytest.raises(ValueError, match="unknown chat"):
            pending.settle(ready, store, "nope")
    assert one not in look(ready)[1]
    add(ready, STRANGER, "Hello, are you there?")
    assert one in look(ready)[1]


def test_a_missing_bridge_copy_still_gives_the_old_picture(ready, monkeypatch):
    def broken(*args):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(pending, "sync", broken)
    found, chats = look(ready)
    assert found["up_to_date"] is False and chats


def draft(cfg, jid, text):
    opened = []
    with Store(cfg.store_path) as store:
        pending.open_draft(cfg, store, chat_id(jid), text, opener=opened.append)
    return opened


def test_a_draft_is_only_handed_to_the_whatsapp_app(ready):
    (url,) = draft(ready, RAVI_LID, "At home & free.\nCome?")
    parts = urlsplit(url)
    assert (parts.scheme, parts.netloc) == ("whatsapp", "send")  # the app here, no web address
    assert parse_qs(parts.query) == {"phone": ["919800000006"], "text": ["At home & free.\nCome?"]}


@pytest.mark.parametrize(
    ("jid", "text", "why"),
    [
        (GROUP_ACTIVE, "Yes", "group"),
        (STRANGER, "  ", "empty"),
        (STRANGER, "My number is [number]", "masked"),
        (STRANGER, "See [link:example.com]", "masked"),
        (STRANGER, "ನ" * 400, "too long"),
    ],
)
def test_drafts_that_cannot_be_right_are_refused(ready, jid, text, why):
    with pytest.raises(ValueError, match=why):
        draft(ready, jid, text)


def test_nothing_here_can_send_or_delete():
    source = inspect.getsource(pending)
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names |= {str(node.module), *(a.name for a in node.names)}
    banned = {"delete_chats", "urllib.request", "http.client", "socket", "subprocess", "requests"}
    assert not names & banned
    assert "bridge_api_url" not in source and "https:" not in source
