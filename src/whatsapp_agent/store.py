"""the agent's own SQLite store. The only database the agent ever writes to."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    jid             TEXT PRIMARY KEY,
    name            TEXT,
    kind            TEXT NOT NULL,
    last_message_at TEXT,
    last_read_at    TEXT,
    synced_at       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    chat_jid  TEXT NOT NULL,
    id        TEXT NOT NULL,
    sender    TEXT,
    content   TEXT,
    ts        TEXT,
    ts_epoch  INTEGER,
    from_me   INTEGER NOT NULL,
    media_type TEXT,
    deleted   INTEGER NOT NULL DEFAULT 0,
    quoted_id TEXT,
    PRIMARY KEY (chat_jid, id)
);
CREATE INDEX IF NOT EXISTS idx_messages_chat_ts ON messages (chat_jid, ts_epoch);
CREATE INDEX IF NOT EXISTS idx_messages_from_me ON messages (from_me);
CREATE TABLE IF NOT EXISTS contacts (
    jid           TEXT PRIMARY KEY,
    user          TEXT,
    first_name    TEXT,
    full_name     TEXT,
    push_name     TEXT,
    business_name TEXT
);
CREATE INDEX IF NOT EXISTS idx_contacts_user ON contacts (user);
CREATE TABLE IF NOT EXISTS lid_map (
    lid TEXT PRIMARY KEY,
    pn  TEXT
);
CREATE TABLE IF NOT EXISTS classifications (
    chat_jid     TEXT PRIMARY KEY,
    bucket       TEXT NOT NULL,
    confidence   REAL NOT NULL,
    reasons      TEXT NOT NULL,
    display_name TEXT,
    computed_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
    chat_jid   TEXT NOT NULL,
    source     TEXT NOT NULL CHECK (source IN ('user', 'claude')),
    bucket     TEXT NOT NULL,
    reason     TEXT,
    decided_at TEXT NOT NULL,
    PRIMARY KEY (chat_jid, source)
);
CREATE TABLE IF NOT EXISTS style_profiles (
    scope       TEXT PRIMARY KEY,
    profile     TEXT NOT NULL,
    computed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS festival_examples (
    chat_jid     TEXT NOT NULL,
    wish_id      TEXT NOT NULL,
    festival     TEXT NOT NULL,
    relationship TEXT NOT NULL,
    wish_text    TEXT,
    reply_text   TEXT NOT NULL,
    wish_at      TEXT,
    PRIMARY KEY (chat_jid, wish_id)
);
-- What the analysis found. It points at messages and never changes them.
CREATE TABLE IF NOT EXISTS insight_conversations (
    conversation_id   TEXT PRIMARY KEY,
    summary           TEXT NOT NULL,
    summary_at        TEXT NOT NULL,
    last_message_id   TEXT NOT NULL,
    window_hash       TEXT NOT NULL,
    validation_status TEXT NOT NULL CHECK (validation_status IN ('valid', 'flagged')),
    validation_errors TEXT NOT NULL,
    model             TEXT NOT NULL,
    schema_version    TEXT NOT NULL,
    analysed_at       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS insight_items (
    item_id         TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES insight_conversations ON DELETE CASCADE,
    type            TEXT NOT NULL,
    owner           TEXT NOT NULL,
    status          TEXT NOT NULL,
    due_date        TEXT,
    validation      TEXT NOT NULL CHECK (validation IN ('valid', 'flagged')),
    by_owner        INTEGER NOT NULL DEFAULT 0,
    item            TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_insight_items_open ON insight_items (status, owner);
CREATE TABLE IF NOT EXISTS insight_sources (
    item_id    TEXT NOT NULL REFERENCES insight_items ON DELETE CASCADE,
    chat_jid   TEXT NOT NULL,
    message_id TEXT NOT NULL,
    role       TEXT NOT NULL CHECK (role IN ('source', 'settled')),
    PRIMARY KEY (item_id, chat_jid, message_id, role)
);
-- One row for each look at a conversation, also for an answer that was thrown away.
CREATE TABLE IF NOT EXISTS insight_runs (
    id              INTEGER PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    window_hash     TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('valid', 'flagged', 'rejected')),
    errors          TEXT NOT NULL,
    model           TEXT NOT NULL,
    at              TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS writing_people (
    conversation_id TEXT PRIMARY KEY,
    profile         TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS writing_drafts (
    id              INTEGER PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    draft           TEXT NOT NULL,
    final           TEXT,
    outcome         TEXT CHECK (outcome IN ('same', 'edited', 'other')),
    shown_at        INTEGER NOT NULL,
    settled_at      INTEGER
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, timeout=15)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------ meta

    def set_meta(self, key: str, value: object) -> None:
        self.conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )

    def get_meta(self, key: str, default: object = None) -> object:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    # ------------------------------------------------------------ decisions

    def record_decision(self, chat_jid: str, source: str, bucket: str, reason: str | None) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO decisions (chat_jid, source, bucket, reason, decided_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT (chat_jid, source) DO UPDATE SET "
                "bucket = excluded.bucket, reason = excluded.reason, decided_at = excluded.decided_at",
                (chat_jid, source, bucket, reason, now_iso()),
            )

    def decisions(self) -> dict[str, dict[str, sqlite3.Row]]:
        out: dict[str, dict[str, sqlite3.Row]] = {}
        for row in self.conn.execute("SELECT * FROM decisions"):
            out.setdefault(row["chat_jid"], {})[row["source"]] = row
        return out
