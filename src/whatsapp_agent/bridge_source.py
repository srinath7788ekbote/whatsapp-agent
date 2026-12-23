"""Read-only access to the bridge's SQLite files.

Both databases are opened with SQLite's mode=ro URI plus PRAGMA query_only, so
no statement issued through these connections can modify them. The agent never
talks to the bridge's HTTP API from here.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class BridgeUnavailable(RuntimeError):
    """The bridge database is missing or unreadable."""


def connect_readonly(path: Path) -> sqlite3.Connection:
    path = Path(path)
    if not path.is_file():
        raise BridgeUnavailable(f"Bridge database not found: {path}")
    uri = path.resolve().as_uri() + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=15)
        conn.execute("PRAGMA query_only = ON")
    except sqlite3.Error as exc:
        raise BridgeUnavailable(f"Cannot open {path} read-only: {exc}") from exc
    conn.row_factory = sqlite3.Row
    return conn


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _has_table(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    return row is not None


class BridgeSource:
    """Iterates chats, messages and contacts from the bridge's two databases."""

    def __init__(self, messages_db: Path, whatsmeow_db: Path | None = None):
        self.messages_db = Path(messages_db)
        self.whatsmeow_db = Path(whatsmeow_db) if whatsmeow_db else None

    @contextmanager
    def _messages(self) -> Iterator[sqlite3.Connection]:
        conn = connect_readonly(self.messages_db)
        try:
            yield conn
        finally:
            conn.close()

    def iter_chats(self) -> Iterator[dict]:
        with self._messages() as conn:
            cols = _columns(conn, "chats")
            read_col = "last_read_time" if "last_read_time" in cols else "NULL"
            yield from (
                dict(row)
                for row in conn.execute(
                    f"SELECT jid, name, last_message_time, {read_col} AS last_read_time FROM chats"
                )
            )

    def iter_messages(self, batch: int = 5000) -> Iterator[dict]:
        with self._messages() as conn:
            cols = _columns(conn, "messages")
            deleted = "deleted_at" if "deleted_at" in cols else "NULL"
            quoted = "quoted_message_id" if "quoted_message_id" in cols else "NULL"
            cur = conn.execute(
                "SELECT id, chat_jid, sender, content, timestamp, is_from_me, media_type, "
                f"{deleted} AS deleted_at, {quoted} AS quoted_message_id FROM messages"
            )
            while rows := cur.fetchmany(batch):
                yield from (dict(r) for r in rows)

    def iter_contacts(self) -> Iterator[dict]:
        if not self.whatsmeow_db or not self.whatsmeow_db.is_file():
            return
        conn = connect_readonly(self.whatsmeow_db)
        try:
            if not _has_table(conn, "whatsmeow_contacts"):
                return
            cols = _columns(conn, "whatsmeow_contacts")
            wanted = ["their_jid", "first_name", "full_name", "push_name", "business_name"]
            select = ", ".join(c if c in cols else f"NULL AS {c}" for c in wanted)
            yield from (dict(r) for r in conn.execute(f"SELECT {select} FROM whatsmeow_contacts"))
        finally:
            conn.close()

    def iter_lid_map(self) -> Iterator[dict]:
        if not self.whatsmeow_db or not self.whatsmeow_db.is_file():
            return
        conn = connect_readonly(self.whatsmeow_db)
        try:
            if _has_table(conn, "whatsmeow_lid_map"):
                yield from (dict(r) for r in conn.execute("SELECT lid, pn FROM whatsmeow_lid_map"))
        finally:
            conn.close()
