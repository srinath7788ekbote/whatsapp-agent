"""Rules-first junk classifier.

Buckets:
  delete     you never wrote, not a saved contact, and promo/business/link signals
  review     mixed or weak signals; Claude may suggest delete or keep
  keep       you wrote in it, or it is a saved contact
  protected  configured, or carries transactional signals (OTPs, debits, policies)
  ignore     status updates and broadcast lists, not chats to triage

Precedence: user decision > protected (config) > keep > protected (signals) >
delete/review. A Claude suggestion only ever applies to a chat whose computed
bucket is review, and can only move it to delete or keep.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from .config import Config
from .store import Store, now_iso
from .textutil import has_financial, has_link, jid_server, jid_user, promo_hits

BUCKETS = ("delete", "review", "keep", "protected", "ignore")
CLAUDE_ALLOWED = ("delete", "keep")
SIGNAL_WINDOW = 200  # latest inbound text messages scanned per chat
MIN_SIGNAL_MSGS = 3  # one promo word or link is not a pattern; a real person sends those too


@dataclass
class ChatFeatures:
    jid: str
    kind: str
    display_name: str
    inbound: int = 0
    outbound: int = 0
    outbound_elsewhere: int = 0  # sent to the same person under their other JID (phone or LID)
    last_activity: str | None = None
    saved_contact: bool = False
    business: bool = False
    text_inbound: int = 0
    promo_msgs: int = 0
    promo_total: int = 0
    link_msgs: int = 0
    financial_msgs: int = 0
    protected_config: bool = False


@dataclass
class Verdict:
    bucket: str
    confidence: float
    reasons: list[str] = field(default_factory=list)


def _contact_index(store: Store) -> tuple[dict[str, dict], dict[str, str]]:
    """One contact entry for each phone number, and the LID -> phone map.

    A person can have a row for each of their ids with the name on only one of them.
    """
    lid_map = {r["lid"]: r["pn"] for r in store.conn.execute("SELECT lid, pn FROM lid_map")}
    contacts: dict[str, dict] = {}
    for row in store.conn.execute("SELECT * FROM contacts"):
        entry = contacts.setdefault(lid_map.get(row["user"], row["user"]), {})
        for key in row.keys():  # noqa: SIM118 - a sqlite3.Row iterates over its values
            entry[key] = entry.get(key) or row[key]
    return contacts, lid_map


def _lookup_contact(
    jid: str, contacts: dict[str, dict], lid_map: dict[str, str]
) -> tuple[dict | None, str]:
    """Contact entry and the phone-number user for a chat JID (LIDs resolved)."""
    user = jid_user(jid)
    phone = lid_map.get(user, user) if jid_server(jid) == "lid" else user
    return contacts.get(phone), phone


def build_features(store: Store, cfg: Config) -> list[ChatFeatures]:
    contacts, lid_map = _contact_index(store)
    feats: dict[str, ChatFeatures] = {}
    phones: dict[str, str] = {}

    for chat in store.conn.execute("SELECT jid, name, kind, last_message_at FROM chats"):
        contact, phone = _lookup_contact(chat["jid"], contacts, lid_map)
        contact = contact or {}
        if chat["kind"] == "direct":
            phones[chat["jid"]] = phone
        display = (
            contact.get("full_name")
            or contact.get("business_name")
            or chat["name"]
            or contact.get("push_name")
            or phone
        )
        feats[chat["jid"]] = ChatFeatures(
            jid=chat["jid"],
            kind=chat["kind"],
            display_name=display,
            last_activity=chat["last_message_at"],
            saved_contact=bool(contact.get("full_name")),
            business=bool(contact.get("business_name")),
            protected_config=(
                cfg.is_protected_number(phone)
                or cfg.is_protected_name(
                    display, chat["name"], contact.get("business_name"), contact.get("push_name")
                )
            ),
        )

    for row in store.conn.execute(
        "SELECT chat_jid, SUM(from_me) AS out_n, SUM(1 - from_me) AS in_n, MAX(ts) AS last_ts "
        "FROM messages WHERE deleted = 0 GROUP BY chat_jid"
    ):
        f = feats.get(row["chat_jid"])
        if f is None:
            continue
        f.outbound, f.inbound = row["out_n"] or 0, row["in_n"] or 0
        if row["last_ts"] and (not f.last_activity or row["last_ts"] > f.last_activity):
            f.last_activity = row["last_ts"]

    sent_to: dict[str, int] = {}
    for jid, phone in phones.items():
        sent_to[phone] = sent_to.get(phone, 0) + feats[jid].outbound
    for jid, phone in phones.items():
        feats[jid].outbound_elsewhere = sent_to[phone] - feats[jid].outbound

    for row in store.conn.execute(
        "SELECT chat_jid, content FROM ("
        "  SELECT chat_jid, content, ROW_NUMBER() OVER ("
        "    PARTITION BY chat_jid ORDER BY ts_epoch DESC) AS rn"
        "  FROM messages WHERE from_me = 0 AND deleted = 0 AND content IS NOT NULL AND content != ''"
        ") WHERE rn <= ?",
        (SIGNAL_WINDOW,),
    ):
        f = feats.get(row["chat_jid"])
        if f is None:
            continue
        text = row["content"]
        f.text_inbound += 1
        hits = promo_hits(text)
        f.promo_total += hits
        f.promo_msgs += 1 if hits else 0
        f.link_msgs += 1 if has_link(text) else 0
        f.financial_msgs += 1 if has_financial(text) else 0

    return list(feats.values())


def decide(f: ChatFeatures, contacts_available: bool = True) -> Verdict:
    if f.kind == "status":
        return Verdict("ignore", 1.0, ["status_updates"])
    if f.kind == "broadcast":
        return Verdict("ignore", 1.0, ["your_broadcast_list"])
    if f.protected_config:
        return Verdict("protected", 1.0, ["protected_config"])
    if f.outbound > 0:
        return Verdict("keep", 0.95, [f"you_sent:{f.outbound}"])
    if f.outbound_elsewhere > 0:
        return Verdict("keep", 0.95, [f"you_sent_in_linked_chat:{f.outbound_elsewhere}"])
    if f.kind == "direct" and f.saved_contact:
        return Verdict("keep", 0.9, ["saved_contact"])
    if f.financial_msgs:
        return Verdict("protected", 0.8, [f"financial_signals:{f.financial_msgs}"])

    promo_share = f.promo_msgs / f.text_inbound if f.text_inbound else 0.0
    link_share = f.link_msgs / f.text_inbound if f.text_inbound else 0.0

    if f.kind == "channel":
        return Verdict("review", 0.5, ["channel_you_follow"])
    if f.kind == "bot":
        return Verdict("review", 0.5, ["assistant_chat"])
    if f.kind == "group":
        if f.text_inbound >= 10 and promo_share >= 0.6:
            reasons = ["group_silent", f"promo_share:{promo_share:.2f}"]
            if not contacts_available:
                return Verdict("review", 0.5, [*reasons, "contacts_unavailable"])
            return Verdict("delete", 0.7, reasons)
        return Verdict("review", 0.4, ["group_silent"])
    if f.inbound == 0:
        return Verdict("review", 0.3, ["no_messages_in_sync_window"])

    reasons = ["no_outbound", "not_saved_contact"]
    signals: list[str] = []
    if f.business:
        signals.append("business_account")
    if f.promo_msgs >= MIN_SIGNAL_MSGS:
        signals.append(f"promo_share:{promo_share:.2f}")
    if f.link_msgs >= MIN_SIGNAL_MSGS and link_share >= 0.3:
        signals.append(f"link_share:{link_share:.2f}")

    if not signals:
        return Verdict("review", 0.5, [*reasons, "no_promo_signals"])
    verdict = Verdict("delete", min(0.95, 0.7 + 0.1 * len(signals)), reasons + signals)
    if not contacts_available:
        # Without the address book, "not a saved contact" is unknowable.
        return Verdict("review", 0.5, [*verdict.reasons, "contacts_unavailable"])
    return verdict


def effective(computed: str, decisions: dict | None) -> tuple[str, str]:
    """(bucket, source) after user and Claude decisions."""
    decisions = decisions or {}
    if "user" in decisions:
        return decisions["user"]["bucket"], "user"
    if computed == "review" and "claude" in decisions:
        bucket = decisions["claude"]["bucket"]
        if bucket in CLAUDE_ALLOWED:
            return bucket, "claude"
    return computed, "rules"


def contacts_available(store: Store) -> bool:
    row = store.conn.execute("SELECT COUNT(*) FROM contacts WHERE full_name IS NOT NULL").fetchone()
    return row[0] > 0


def classify_all(store: Store, cfg: Config) -> dict[str, int]:
    available = contacts_available(store)
    computed_at = now_iso()
    rows = []
    counts = dict.fromkeys(BUCKETS, 0)
    for f in build_features(store, cfg):
        v = decide(f, available)
        counts[v.bucket] += 1
        rows.append(
            (
                f.jid,
                v.bucket,
                round(v.confidence, 2),
                json.dumps(v.reasons),
                f.display_name,
                computed_at,
            )
        )
    with store.conn:
        store.conn.execute("DELETE FROM classifications")
        store.conn.executemany(
            "INSERT INTO classifications (chat_jid, bucket, confidence, reasons, display_name, computed_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            rows,
        )
        store.set_meta("contacts_available", available)
    return counts
