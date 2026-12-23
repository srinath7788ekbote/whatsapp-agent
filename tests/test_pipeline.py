import csv
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest
from conftest import (
    AMMA,
    BANK,
    CHANNEL,
    COURIER,
    FRIEND,
    GROUP_ACTIVE,
    GROUP_SILENT,
    PROMO_TEXT,
    RAVI_LID,
    SHOP,
    STATUS,
    STRANGER,
    build_bridge,
    write_config,
)

from whatsapp_agent import tools
from whatsapp_agent.bridge_source import BridgeSource, connect_readonly
from whatsapp_agent.classify import classify_all
from whatsapp_agent.config import load_config
from whatsapp_agent.export import export_csv
from whatsapp_agent.ingest import sync
from whatsapp_agent.store import Store
from whatsapp_agent.style import build_festival_corpus, build_profiles


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(cfg) -> Store:
    store = Store(cfg.store_path)
    sync(BridgeSource(cfg.bridge_messages_db, cfg.bridge_whatsmeow_db), store)
    classify_all(store, cfg)
    build_profiles(store, cfg)
    build_festival_corpus(store, cfg)
    return store


def _buckets(store: Store) -> dict[str, str]:
    return {r["chat_jid"]: r["bucket"] for r in tools.list_chats(store, limit=500)}


# ---------------------------------------------------------------- read-only


def test_bridge_connection_refuses_writes(bridge):
    conn = connect_readonly(bridge[0])
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM messages")
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("CREATE TABLE x (y)")
    conn.close()


def test_sync_leaves_bridge_files_untouched(cfg):
    before = (_sha(cfg.bridge_messages_db), _sha(cfg.bridge_whatsmeow_db))
    _run(cfg).close()
    assert (_sha(cfg.bridge_messages_db), _sha(cfg.bridge_whatsmeow_db)) == before


def test_sync_is_idempotent(cfg):
    store = Store(cfg.store_path)
    source = BridgeSource(cfg.bridge_messages_db, cfg.bridge_whatsmeow_db)
    first = sync(source, store)
    counts = [
        store.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in ("chats", "messages", "contacts", "lid_map")
    ]
    second = sync(source, store)
    again = [
        store.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in ("chats", "messages", "contacts", "lid_map")
    ]
    assert first.__dict__ == second.__dict__
    assert counts == again
    assert first.saved_contacts == 3  # Amma, Ravi Kumar, Kiran; businesses have no full_name
    store.close()


# ---------------------------------------------------------------- classification


def test_buckets(cfg):
    store = _run(cfg)
    b = _buckets(store)
    assert b[SHOP] == "delete"  # business, promo, links, never replied
    assert b[PROMO_TEXT] == "delete"  # unknown sender, promo-heavy
    assert b[BANK] == "protected"  # built-in name pattern
    assert b[COURIER] == "protected"  # OTP signal
    assert b[STRANGER] == "review"  # unknown, no promo signals
    assert b[GROUP_SILENT] == "review"
    assert b[GROUP_ACTIVE] == "keep"  # you posted
    assert b[AMMA] == "keep"
    assert b[FRIEND] == "keep"
    assert b[RAVI_LID] == "keep"  # LID resolved to a saved contact
    assert b[CHANNEL] == "review"
    assert b[STATUS] == "ignore"
    store.close()


def test_missing_address_book_never_lists_deletes(tmp_path):
    bridge_dir = tmp_path / "b"
    bridge_dir.mkdir()
    cfg = load_config(write_config(tmp_path, *build_bridge(bridge_dir, with_contacts=False)))
    store = _run(cfg)
    b = _buckets(store)
    assert "delete" not in {b[SHOP], b[PROMO_TEXT]}
    row = next(r for r in tools.list_chats(store, "review", 500) if r["chat_jid"] == SHOP)
    assert "contacts_unavailable" in row["reasons"]
    store.close()


def test_configured_protected_number_beats_everything(tmp_path):
    bridge_dir = tmp_path / "b"
    bridge_dir.mkdir()
    path = write_config(tmp_path, *build_bridge(bridge_dir))
    path.write_text(path.read_text().replace("numbers = []", "numbers = ['+91 98000 00002']"))
    store = _run(load_config(path))
    assert _buckets(store)[SHOP] == "protected"
    store.close()


# ---------------------------------------------------------------- decisions


def test_claude_can_only_settle_review_chats(cfg):
    store = _run(cfg)
    result = tools.record_review_verdict(store, STRANGER, "delete", "one-off unknown sender")
    assert result["suggested"] == "delete"
    assert _buckets(store)[STRANGER] == "delete"
    with pytest.raises(ValueError, match="review bucket"):
        tools.record_review_verdict(store, AMMA, "delete", "nope")
    with pytest.raises(ValueError, match="review bucket"):
        tools.record_review_verdict(store, BANK, "delete", "nope")
    with pytest.raises(ValueError, match="verdict"):
        tools.record_review_verdict(store, STRANGER, "protected", "nope")
    store.close()


def test_user_decision_wins_and_survives_reclassify(cfg):
    store = _run(cfg)
    tools.record_review_verdict(store, GROUP_SILENT, "delete", "noisy group")
    store.record_decision(GROUP_SILENT, "user", "keep", "society updates matter")
    classify_all(store, cfg)
    row = next(r for r in tools.list_chats(store, limit=500) if r["chat_jid"] == GROUP_SILENT)
    assert (row["bucket"], row["decided_by"]) == ("keep", "user")
    store.close()


# ---------------------------------------------------------------- style


def test_style_uses_only_your_messages(cfg):
    store = _run(cfg)
    profile = tools.style_profile(store, "all")["profile"]
    blob = json.dumps(profile, ensure_ascii=False)
    assert "Mega sale" not in blob and "Water supply" not in blob
    assert profile["messages"] == 12  # 11 replies + the Diwali reply
    assert "ok" in profile["frequent_short_replies"]
    assert "98000" not in blob  # examples are redacted
    assert profile["script_share"]["kannada"] > 0
    store.close()


def test_festival_reply_paired(cfg):
    store = _run(cfg)
    examples = tools.festival_examples(store, festival="diwali")
    assert len(examples) == 1
    assert examples[0]["relationship"] == "family"
    assert examples[0]["reply_text"].startswith("Happy Diwali Amma")
    store.close()


# ---------------------------------------------------------------- export and review sample


def test_export_lists_deletes_first(cfg):
    store = _run(cfg)
    path, n = export_csv(store, cfg.export_dir)
    with path.open(encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    assert n == len(rows) > 0
    assert rows[0]["bucket"] == "delete"
    assert {r["bucket"] for r in rows} <= {"delete", "review", "protected"}
    assert all("4321" not in r["last_inbound_redacted"] for r in rows)  # account masked
    store.close()


def test_review_sample_is_redacted(cfg):
    store = _run(cfg)
    sample = tools.review_sample(store, SHOP, n=5)
    text = " ".join(m["text"] for m in sample["messages"])
    assert "[link:shopkart.example]" in text and "/s0" not in text
    store.close()


@pytest.mark.parametrize("chat", [AMMA, FRIEND, BANK, COURIER, STATUS])
def test_review_sample_refused_for_keep_protected_and_ignore(cfg, chat):
    store = _run(cfg)
    with pytest.raises(ValueError, match="only available"):
        tools.review_sample(store, chat)
    store.close()
