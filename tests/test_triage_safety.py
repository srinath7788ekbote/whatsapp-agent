"""Regression tests: real people must not land in delete, and private data must not leak."""

import csv
import json
from pathlib import Path

import pytest

from whatsapp_agent import tools
from whatsapp_agent.classify import classify_all
from whatsapp_agent.config import Config, load_config
from whatsapp_agent.export import export_csv
from whatsapp_agent.store import Store
from whatsapp_agent.style import build_profiles
from whatsapp_agent.textutil import chat_kind, jid_user, promo_hits

PERSON = "919800000001@s.whatsapp.net"
OTHER = "919800000002@s.whatsapp.net"
SAVED = "919811111111@s.whatsapp.net"
GROUP = "120363000000009@g.us"
LID = "123456789012345@lid"
PROMO = "Mega sale! Flat 50% off, shop now"


def _config(tmp_path: Path, body: str = "") -> Config:
    path = tmp_path / "config.toml"
    path.write_text(
        f"[store]\npath = '{tmp_path / 'agent.db'}'\nexport_dir = '{tmp_path / 'exports'}'\n{body}",
        encoding="utf-8",
    )
    return load_config(path)


def _store(
    cfg: Config,
    messages: list[tuple[str, str, int]],
    names: dict[str, str] | None = None,
    contacts: bool = True,
    lids: dict[str, str] | None = None,
) -> Store:
    """A store holding (chat, text, from_me) messages, plus one unrelated saved contact."""
    store = Store(cfg.store_path)
    with store.conn:
        for jid in dict.fromkeys(m[0] for m in messages):
            store.conn.execute(
                "INSERT INTO chats (jid, name, kind, synced_at) VALUES (?, ?, ?, 't')",
                (jid, (names or {}).get(jid), chat_kind(jid)),
            )
        for i, (jid, text, from_me) in enumerate(messages):
            store.conn.execute(
                "INSERT INTO messages (chat_jid, id, content, ts, ts_epoch, from_me) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (jid, f"M{i}", text, f"2026-11-01T10:00:{i:02d}+00:00", i, from_me),
            )
        if contacts:
            store.conn.execute(
                "INSERT INTO contacts (jid, user, full_name) VALUES (?, ?, 'Saved Person')",
                (SAVED, jid_user(SAVED)),
            )
        for lid, phone in (lids or {}).items():
            store.conn.execute("INSERT INTO lid_map (lid, pn) VALUES (?, ?)", (lid, phone))
    return store


def _bucket(store: Store, cfg: Config, jid: str) -> str:
    classify_all(store, cfg)
    return next(r["bucket"] for r in tools.list_chats(store, limit=500) if r["chat_jid"] == jid)


# ---------------------------------------------------------------- never delete a real person


@pytest.mark.parametrize(
    "text",
    [
        "Hi, is this flat 302?",
        "We can seat up to 5 people",
        "This is my new number, I am at https://maps.app.goo.gl/x",
        "Great deal on that car!",
    ],
)
def test_single_message_from_unknown_person_goes_to_review(tmp_path, text):
    cfg = _config(tmp_path)
    with _store(cfg, [(PERSON, text, 0)]) as store:
        assert _bucket(store, cfg, PERSON) == "review"


def test_repeated_promo_or_links_still_go_to_delete(tmp_path):
    cfg = _config(tmp_path)
    links = [(OTHER, f"see https://x.example/{i}", 0) for i in range(3)]
    with _store(cfg, [(PERSON, PROMO, 0)] * 3 + links) as store:
        assert _bucket(store, cfg, PERSON) == "delete"
        assert _bucket(store, cfg, OTHER) == "delete"


def test_addresses_and_counts_are_not_promo():
    assert promo_hits("Come to flat 302") == 0
    assert promo_hits("up to 5 people") == 0
    for promo in ("flat 50%", "Flat Rs. 200", "flat 100 off", "upto 70%", "up to 500 off"):
        assert promo_hits(promo) == 1, promo


def test_promo_group_waits_in_review_without_address_book(tmp_path):
    cfg = _config(tmp_path)
    with _store(cfg, [(GROUP, PROMO, 0)] * 12, contacts=False) as store:
        assert _bucket(store, cfg, GROUP) == "review"
        with pytest.raises(ValueError, match="address book"):
            tools.record_review_verdict(store, GROUP, "delete", "promo")
        assert tools.record_review_verdict(store, GROUP, "keep", "useful")["suggested"] == "keep"


def test_promo_group_is_deletable_with_address_book(tmp_path):
    cfg = _config(tmp_path)
    with _store(cfg, [(GROUP, PROMO, 0)] * 12) as store:
        assert _bucket(store, cfg, GROUP) == "delete"


def test_reply_in_phone_chat_keeps_the_same_persons_lid_chat(tmp_path):
    cfg = _config(tmp_path)
    messages = [(LID, PROMO, 0)] * 3 + [(PERSON, "hello", 1)]
    with _store(cfg, messages, lids={jid_user(LID): jid_user(PERSON)}) as store:
        assert _bucket(store, cfg, LID) == "keep"


@pytest.mark.parametrize(
    "number", ["+91 98000 00001", "98000 00001", "098000 00001", "0091 98000 00001"]
)
def test_protected_number_matches_however_it_is_typed(tmp_path, number):
    cfg = _config(tmp_path, f"[protected]\nnumbers = ['{number}']\n")
    with _store(cfg, [(PERSON, PROMO, 0)] * 3 + [(OTHER, PROMO, 0)] * 3) as store:
        assert _bucket(store, cfg, PERSON) == "protected"
        assert _bucket(store, cfg, OTHER) == "delete"


@pytest.mark.parametrize("number", ["12345", "Amma"])
def test_unusable_protected_number_is_rejected(tmp_path, number):
    with pytest.raises(ValueError, match="protected number"):
        _config(tmp_path, f"[protected]\nnumbers = ['{number}']\n")


# ---------------------------------------------------------------- leaks


def test_frequent_short_replies_carry_no_private_numbers(tmp_path):
    cfg = _config(tmp_path)
    secrets = ["98765 43210", "PIN 482211", "482-211", "123456789", "someone@okbank"]
    texts = [s for s in secrets for _ in range(2)] + ["ok"] * 3 + ["at 6"] * 2
    with _store(cfg, [(PERSON, t, 1) for t in texts]) as store:
        classify_all(store, cfg)
        build_profiles(store, cfg)
        replies = tools.style_profile(store)["profile"]["frequent_short_replies"]
    assert replies == ["ok", "at 6"]


def test_csv_cells_cannot_start_a_formula(tmp_path):
    cfg = _config(tmp_path)
    chats = {PERSON: "=cmd|'/c calc'!A0", OTHER: "Plain name"}
    with _store(cfg, [(PERSON, "@SUM(1+1)", 0), (OTHER, " =1+1", 0)], names=chats) as store:
        classify_all(store, cfg)
        path, _ = export_csv(store, cfg.export_dir)
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = {r["chat_jid"]: r for r in csv.DictReader(fh)}
    assert rows[PERSON]["name"] == "'=cmd|'/c calc'!A0"
    assert rows[PERSON]["last_inbound_redacted"] == "'@SUM(1+1)"
    assert rows[OTHER]["last_inbound_redacted"] == "' =1+1"
    assert rows[OTHER]["name"] == "Plain name"


# ---------------------------------------------------------------- relationships


def _scopes(cfg: Config, store: Store) -> dict[str, int]:
    classify_all(store, cfg)
    return build_profiles(store, cfg)


def test_name_with_a_digit_does_not_match_phone_numbers(tmp_path):
    cfg = _config(tmp_path, "[relationships]\nfamily = ['Uncle 2']\n")
    messages = [(OTHER, f"hello {i}", 1) for i in range(10)]
    with _store(cfg, messages, names={OTHER: "Plumber"}) as store:
        assert "family" not in _scopes(cfg, store)
    named = tmp_path / "named"
    named.mkdir()
    cfg = _config(named, "[relationships]\nfamily = ['Uncle 2']\n")
    with _store(cfg, messages, names={OTHER: "Uncle 2"}) as store:
        assert _scopes(cfg, store)["family"] == 10


def test_relationship_number_matches_a_lid_chat(tmp_path):
    cfg = _config(tmp_path, f"[relationships]\nfriends = {json.dumps(['+91 98000 00001'])}\n")
    messages = [(LID, f"hello {i}", 1) for i in range(10)]
    with _store(cfg, messages, lids={jid_user(LID): jid_user(PERSON)}) as store:
        assert _scopes(cfg, store)["friends"] == 10
