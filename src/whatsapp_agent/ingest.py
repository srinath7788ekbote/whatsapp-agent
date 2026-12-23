"""Copy the bridge's data into the agent's store. Idempotent: re-runs upsert."""

from __future__ import annotations

from dataclasses import dataclass

from .bridge_source import BridgeSource
from .store import Store, now_iso
from .textutil import chat_kind, jid_user, parse_ts


@dataclass
class SyncResult:
    chats: int = 0
    messages: int = 0
    contacts: int = 0
    saved_contacts: int = 0
    lid_mappings: int = 0
    skipped_messages: int = 0


def _iso(value: object) -> str | None:
    dt = parse_ts(value)
    return dt.isoformat() if dt else None


def sync(source: BridgeSource, store: Store) -> SyncResult:
    result = SyncResult()
    synced_at = now_iso()
    conn = store.conn

    with conn:  # one transaction: a failed sync leaves the store as it was
        chat_rows = [
            (
                c["jid"],
                c["name"],
                chat_kind(c["jid"]),
                _iso(c["last_message_time"]),
                _iso(c["last_read_time"]),
                synced_at,
            )
            for c in source.iter_chats()
            if c["jid"]
        ]
        conn.executemany(
            "INSERT INTO chats (jid, name, kind, last_message_at, last_read_at, synced_at) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (jid) DO UPDATE SET "
            "name = COALESCE(excluded.name, chats.name), kind = excluded.kind, "
            "last_message_at = excluded.last_message_at, last_read_at = excluded.last_read_at, "
            "synced_at = excluded.synced_at",
            chat_rows,
        )
        result.chats = len(chat_rows)

        batch: list[tuple] = []

        def flush() -> None:
            conn.executemany(
                "INSERT INTO messages (chat_jid, id, sender, content, ts, ts_epoch, from_me, "
                "media_type, deleted, quoted_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (chat_jid, id) DO UPDATE SET content = excluded.content, "
                "ts = excluded.ts, ts_epoch = excluded.ts_epoch, media_type = excluded.media_type, "
                "deleted = excluded.deleted, quoted_id = COALESCE(excluded.quoted_id, messages.quoted_id)",
                batch,
            )
            batch.clear()

        for m in source.iter_messages():
            if not m["id"] or not m["chat_jid"]:
                result.skipped_messages += 1
                continue
            dt = parse_ts(m["timestamp"])
            batch.append(
                (
                    m["chat_jid"],
                    m["id"],
                    jid_user(m["sender"]) if m["sender"] else None,
                    m["content"],
                    dt.isoformat() if dt else None,
                    int(dt.timestamp()) if dt else None,
                    1 if m["is_from_me"] else 0,
                    m["media_type"] or None,
                    1 if m["deleted_at"] else 0,
                    m["quoted_message_id"],
                )
            )
            result.messages += 1
            if len(batch) >= 5000:
                flush()
        if batch:
            flush()

        contact_rows = [
            (
                c["their_jid"],
                jid_user(c["their_jid"]),
                c["first_name"] or None,
                c["full_name"] or None,
                c["push_name"] or None,
                c["business_name"] or None,
            )
            for c in source.iter_contacts()
            if c["their_jid"]
        ]
        conn.executemany(
            "INSERT INTO contacts (jid, user, first_name, full_name, push_name, business_name) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (jid) DO UPDATE SET user = excluded.user, "
            "first_name = excluded.first_name, full_name = excluded.full_name, "
            "push_name = excluded.push_name, business_name = excluded.business_name",
            contact_rows,
        )
        result.contacts = len(contact_rows)
        result.saved_contacts = sum(1 for r in contact_rows if r[3])

        lid_rows = [
            (jid_user(r["lid"]), jid_user(r["pn"]))
            for r in source.iter_lid_map()
            if r["lid"] and r["pn"]
        ]
        conn.executemany(
            "INSERT INTO lid_map (lid, pn) VALUES (?, ?) "
            "ON CONFLICT (lid) DO UPDATE SET pn = excluded.pn",
            lid_rows,
        )
        result.lid_mappings = len(lid_rows)

        store.set_meta("last_sync", {"at": synced_at, **result.__dict__})
    return result
