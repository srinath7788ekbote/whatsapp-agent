"""Synthetic bridge databases built with the bridge's own table definitions
(whatsapp-bridge/main.go at 26c6957, plus its ensureColumn migrations) and the
whatsmeow tables the upstream MCP server queries."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from whatsapp_agent.config import load_config

BRIDGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    jid TEXT PRIMARY KEY,
    name TEXT,
    last_message_time TIMESTAMP,
    ephemeral_expiration INTEGER NOT NULL DEFAULT 0,
    ephemeral_setting_timestamp INTEGER NOT NULL DEFAULT 0,
    last_read_time TIMESTAMP
);
CREATE TABLE IF NOT EXISTS messages (
    id TEXT,
    chat_jid TEXT,
    sender TEXT,
    content TEXT,
    timestamp TIMESTAMP,
    is_from_me BOOLEAN,
    media_type TEXT,
    filename TEXT,
    url TEXT,
    media_key BLOB,
    file_sha256 BLOB,
    file_enc_sha256 BLOB,
    file_length INTEGER,
    deleted_at TIMESTAMP,
    quoted_message_id TEXT,
    PRIMARY KEY (id, chat_jid),
    FOREIGN KEY (chat_jid) REFERENCES chats(jid)
);
"""

WHATSMEOW_SCHEMA = """
CREATE TABLE whatsmeow_contacts (
    our_jid TEXT, their_jid TEXT, first_name TEXT, full_name TEXT,
    push_name TEXT, business_name TEXT, PRIMARY KEY (our_jid, their_jid)
);
CREATE TABLE whatsmeow_lid_map (lid TEXT PRIMARY KEY, pn TEXT UNIQUE NOT NULL);
"""

ME = "919800000000@s.whatsapp.net"
AMMA = "919800000001@s.whatsapp.net"
SHOP = "919800000002@s.whatsapp.net"
BANK = "919800000003@s.whatsapp.net"
COURIER = "919800000004@s.whatsapp.net"
STRANGER = "919800000005@s.whatsapp.net"
GROUP_SILENT = "120363000000001@g.us"
GROUP_ACTIVE = "120363000000002@g.us"
STATUS = "status@broadcast"
CHANNEL = "120363999000000@newsletter"
RAVI_LID = "123456789012345@lid"
PROMO_TEXT = "919800000007@s.whatsapp.net"
FRIEND = "919800000008@s.whatsapp.net"

CONTACTS = [
    (AMMA, "Amma", "Amma", "Amma", None),
    (SHOP, None, None, "ShopKart", "ShopKart Retail"),
    (BANK, None, None, "HDFC Bank", "HDFC Bank"),
    ("919800000006@s.whatsapp.net", "Ravi", "Ravi Kumar", "Ravi", None),
    (FRIEND, "Kiran", "Kiran", "Kiran", None),
]

OWN_REPLIES = [
    (FRIEND, "Sari guru, naale sigona"),
    (FRIEND, "haha 😂 yes"),
    (FRIEND, "ok"),
    (FRIEND, "ok"),
    (FRIEND, "Bagunnava? Chala rojulu ayindi"),
    (FRIEND, "Call me after 6, my number is +91 98000 11111"),
    (FRIEND, "ನಾಳೆ ಬರ್ತೀನಿ"),
    (GROUP_ACTIVE, "I'll bring the snacks 🙂"),
    (GROUP_ACTIVE, "Done."),
    (AMMA, "Reached safely"),
    (AMMA, "Will call you tonight"),
]


def _ts(i: int, fmt: int = 0) -> str:
    minute = i % 60
    hour = 10 + i // 60
    return (
        f"2026-11-01 {hour:02d}:{minute:02d}:00+05:30",
        f"2026-11-01T{hour - 5:02d}:{minute:02d}:00.123456789Z",
        f"2026-11-01 {hour - 5:02d}:{minute:02d}:00 +0000 UTC",
    )[fmt % 3]


def build_bridge(directory: Path, with_contacts: bool = True) -> tuple[Path, Path]:
    messages_db, whatsmeow_db = directory / "messages.db", directory / "whatsapp.db"
    conn = sqlite3.connect(messages_db)
    conn.executescript(BRIDGE_SCHEMA)
    chats = [
        (AMMA, "Amma"),
        (SHOP, "ShopKart"),
        (BANK, "HDFC Bank"),
        (COURIER, "919800000004"),
        (STRANGER, "919800000005"),
        (GROUP_SILENT, "Apartment Owners"),
        (GROUP_ACTIVE, "Trek Crew"),
        (STATUS, None),
        (CHANNEL, "Tech News"),
        (RAVI_LID, "123456789012345"),
        (PROMO_TEXT, "919800000007"),
        (FRIEND, "Kiran"),
    ]
    conn.executemany(
        "INSERT INTO chats (jid, name, last_message_time) VALUES (?, ?, ?)",
        [(j, n, _ts(500)) for j, n in chats],
    )

    rows: list[tuple] = []
    i = 0

    def msg(
        chat: str,
        text: str | None,
        from_me: bool,
        sender: str | None = None,
        media: str | None = None,
        at: str | None = None,
    ) -> None:
        nonlocal i
        i += 1
        rows.append(
            (
                f"M{i:04d}",
                chat,
                None if from_me else (sender or chat.split("@")[0]),
                text,
                at or _ts(i, i),
                1 if from_me else 0,
                media,
            )
        )

    for k in range(4):
        msg(
            SHOP,
            f"Mega sale! Flat 50% off, use code SAVE{k}. Shop now https://shopkart.example/s{k}",
            False,
        )
    for k in range(3):
        msg(BANK, f"Your OTP for txn is 48{k}211. A/c XX4321 debited Rs. 1,200.00", False)
    msg(COURIER, "Your delivery OTP is 4821", False)
    msg(STRANGER, "hi is this Ravi?", False)
    for k in range(12):
        msg(GROUP_SILENT, f"Water supply off tomorrow {k}", False, sender="919811111111")
    msg(GROUP_ACTIVE, "Who is bringing snacks?", False, sender="919822222222")
    msg(STATUS, "My status update", False, sender="919833333333")
    msg(CHANNEL, "New phone launched", False)
    msg(RAVI_LID, "Where are you?", False, sender="123456789012345")
    for k in range(4):
        msg(PROMO_TEXT, f"Exclusive deal just for you, limited time offer {k}", False)
    msg(FRIEND, "Revoked message", False, at=_ts(1))
    revoked_id = rows[-1][0]

    msg(AMMA, "Happy Diwali beta! 🪔 Lots of blessings", False, at="2026-11-01 08:00:00+05:30")
    msg(AMMA, "Happy Diwali Amma 🙏 see you soon", True, at="2026-11-01 09:00:00+05:30")
    for chat, text in OWN_REPLIES:
        msg(chat, text, True)
    msg(FRIEND, None, False, media="image")

    conn.executemany(
        "INSERT INTO messages (id, chat_jid, sender, content, timestamp, is_from_me, media_type) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.execute("UPDATE messages SET deleted_at = ? WHERE id = ?", (_ts(2), revoked_id))
    conn.commit()
    conn.close()

    conn = sqlite3.connect(whatsmeow_db)
    conn.executescript(WHATSMEOW_SCHEMA)
    if with_contacts:
        conn.executemany(
            "INSERT INTO whatsmeow_contacts VALUES (?, ?, ?, ?, ?, ?)",
            [(ME, jid, first, full, push, biz) for jid, first, full, push, biz in CONTACTS],
        )
    conn.execute("INSERT INTO whatsmeow_lid_map VALUES (?, ?)", ("123456789012345", "919800000006"))
    conn.commit()
    conn.close()
    return messages_db, whatsmeow_db


def write_config(directory: Path, messages_db: Path, whatsmeow_db: Path) -> Path:
    path = directory / "config.toml"
    path.write_text(
        f"""
[bridge]
messages_db = '{messages_db}'
whatsmeow_db = '{whatsmeow_db}'
api_url = 'http://127.0.0.1:9/api'

[store]
path = '{directory / "data" / "whatsapp-agent.db"}'
export_dir = '{directory / "data" / "exports"}'

[protected]
numbers = []
name_patterns = []

[relationships]
family = ["Amma"]
friends = ["Kiran", "+91 98000 00006"]
""",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def bridge(tmp_path: Path) -> tuple[Path, Path]:
    return build_bridge(tmp_path)


@pytest.fixture
def cfg(tmp_path: Path, bridge: tuple[Path, Path]):
    return load_config(write_config(tmp_path, *bridge))
