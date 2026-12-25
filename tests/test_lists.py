"""Sorting chats into WhatsApp lists: who goes where, and what the bridge is given."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from conftest import (
    AMMA,
    BANK,
    COURIER,
    FRIEND,
    GROUP_ACTIVE,
    PROMO_TEXT,
    RAVI_LID,
    SHOP,
    STATUS,
    STRANGER,
)

from whatsapp_agent import cli, lists
from whatsapp_agent.cleanup import chat_id
from whatsapp_agent.store import Store


def add_message(cfg, jid: str, text: str, key: str, from_me: int = 0) -> None:
    conn = sqlite3.connect(cfg.bridge_messages_db)
    conn.execute(
        "INSERT INTO messages (id, chat_jid, sender, content, timestamp, is_from_me) "
        "VALUES (?, ?, ?, ?, '2026-11-01 20:00:00+05:30', ?)",
        (key, jid, jid.split("@")[0], text, from_me),
    )
    conn.commit()
    conn.close()


@pytest.fixture
def ready(cfg):
    conn = sqlite3.connect(cfg.bridge_whatsmeow_db)
    conn.execute("CREATE TABLE whatsmeow_chat_settings (chat_jid TEXT, archived BOOLEAN)")
    conn.execute("INSERT INTO whatsmeow_chat_settings VALUES (?, 1)", (PROMO_TEXT,))
    conn.commit()
    conn.close()
    add_message(cfg, SHOP, "Your order 1234 is out for delivery", "L1")
    add_message(cfg, STRANGER, "I got your order, will bring it", "L2")
    add_message(cfg, STRANGER, "thanks", "L3", from_me=1)
    return cfg


def plan(cfg) -> dict[str, list[str]]:
    assert cli.main(["--config", str(cfg.source_path), "run"]) == 0
    with Store(cfg.store_path) as store:
        found = lists.sort_chats(cfg, store)
    return {name: [c["jid"] for c in chats] for name, chats in found.items()}


def test_every_chat_lands_in_one_list(ready):
    found = plan(ready)
    assert set(found) == {"Orders", "Saved", "Unknown"}
    assert {SHOP, COURIER} <= set(found["Orders"])  # a delivery code is about an order
    assert {AMMA, FRIEND} <= set(found["Saved"])
    assert BANK in found["Unknown"]
    everything = [jid for chats in found.values() for jid in chats]
    assert len(everything) == len(set(everything))


def test_a_person_who_says_order_is_not_a_shop(ready):
    assert STRANGER in plan(ready)["Unknown"]


def test_groups_status_and_archived_chats_are_left_out(ready):
    everything = {jid for chats in plan(ready).values() for jid in chats}
    assert not everything & {GROUP_ACTIVE, STATUS, PROMO_TEXT}


def test_the_owners_choice_wins(ready):
    plan(ready)
    with Store(ready.store_path) as store:
        lists.choose(ready, store, chat_id(BANK), "Orders")
        with pytest.raises(ValueError):
            lists.choose(ready, store, "ffffffff", "Orders")
        with pytest.raises(ValueError):
            lists.choose(ready, store, chat_id(BANK), "Family")
    found = plan(ready)
    assert BANK in found["Orders"] and BANK not in found["Unknown"]


def test_one_person_under_two_ids_is_listed_once(ready):
    conn = sqlite3.connect(ready.bridge_messages_db)
    conn.execute("INSERT INTO chats (jid, name) VALUES ('919800000006@s.whatsapp.net', 'Ravi')")
    conn.commit()
    conn.close()
    saved = plan(ready)["Saved"]
    assert len({"919800000006@s.whatsapp.net", RAVI_LID} & set(saved)) == 1


def test_the_plan_file_is_what_the_bridge_reads(ready):
    plan(ready)
    with Store(ready.store_path) as store:
        path = lists.write_plan(ready, lists.sort_chats(ready, store))
    assert path.parent == ready.store_path.parent
    data = json.loads(path.read_text(encoding="utf-8"))
    assert [entry["name"] for entry in data["lists"]] == ["Orders", "Saved", "Unknown"]
    assert SHOP in data["lists"][0]["chats"]


def test_this_module_cannot_reach_the_bridge():
    source = Path(lists.__file__).read_text(encoding="utf-8")
    for word in ("urllib", "http", "bridge_api_url", "subprocess", "delete_chats"):
        assert word not in source


def planned(cfg) -> dict[str, list[str]]:
    data = json.loads(lists.auto_path(cfg).read_text(encoding="utf-8"))
    return {entry["name"]: entry["chats"] for entry in data["lists"]}


def test_the_watcher_plans_new_chats_and_newly_saved_people(ready):
    assert lists.watch_lists(ready, once=True) == 0
    assert BANK in planned(ready)["Unknown"]
    conn = sqlite3.connect(ready.bridge_whatsmeow_db)
    conn.execute("UPDATE whatsmeow_contacts SET full_name = 'My bank' WHERE their_jid = ?", (BANK,))
    conn.commit()
    conn.close()
    new = "919800000099@s.whatsapp.net"
    conn = sqlite3.connect(ready.bridge_messages_db)
    conn.execute("INSERT INTO chats (jid, name) VALUES (?, 'x')", (new,))
    conn.commit()
    conn.close()
    add_message(ready, new, "Your order 99 has shipped", "L4")
    lists.watch_lists(ready, once=True)
    assert BANK in planned(ready)["Saved"] and new in planned(ready)["Orders"]


def test_an_order_chat_stays_when_the_owner_answers_it(ready):
    lists.watch_lists(ready, once=True)
    assert COURIER in planned(ready)["Orders"]
    add_message(ready, COURIER, "please leave it at the door", "L5", from_me=1)
    lists.watch_lists(ready, once=True)
    assert COURIER in planned(ready)["Orders"]


def test_the_watcher_leaves_the_file_alone_when_nothing_changed(ready):
    lists.watch_lists(ready, once=True)
    before = lists.auto_path(ready).stat().st_mtime_ns
    lists.watch_lists(ready, once=True)
    assert lists.auto_path(ready).stat().st_mtime_ns == before


def test_the_watcher_does_not_touch_the_plan_the_owner_approves(ready):
    lists.watch_lists(ready, once=True)
    assert not lists.plan_path(ready).exists()
