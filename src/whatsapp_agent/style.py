"""Writing-style profile from YOUR outbound messages only, plus a festival
corpus of past greetings you received and how you replied."""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter
from datetime import timedelta

from .config import Config, digits
from .store import Store, now_iso
from .textutil import (
    EMOJI_RE,
    dominant_script,
    festival_of,
    jid_server,
    jid_user,
    redact,
    romanised_hints,
    words,
)

MIN_MESSAGES = 10
REPLY_WINDOW = timedelta(hours=48)
_PHONE_MEMBER_RE = re.compile(r"\+?[\d\s().-]+")  # a number, not a name that contains a digit


def relationship_of(
    chat_name: str | None, jid: str, kind: str, cfg: Config, phone: str | None = None
) -> str:
    """Relationship label for a chat; pass phone when a LID chat resolves to a number."""
    name = (chat_name or "").strip().lower()
    user = phone or jid_user(jid)
    for label, members in cfg.relationships.items():
        for member in members:
            if name and member.strip().lower() == name:
                return label
            if kind == "group" or not _PHONE_MEMBER_RE.fullmatch(member.strip()):
                continue
            d = digits(member)
            if len(d) >= 8 and user.endswith(d[-10:]):
                return label
    return "groups" if kind == "group" else "direct_other"


def _chat_labels(store: Store, cfg: Config) -> dict[str, tuple[str, str]]:
    """jid -> (relationship, display name); classifications carry contact names."""
    names = {
        r["chat_jid"]: r["display_name"]
        for r in store.conn.execute("SELECT chat_jid, display_name FROM classifications")
    }
    lid_map = {r["lid"]: r["pn"] for r in store.conn.execute("SELECT lid, pn FROM lid_map")}
    out = {}
    for chat in store.conn.execute("SELECT jid, name, kind FROM chats"):
        display = names.get(chat["jid"]) or chat["name"]
        is_lid = jid_server(chat["jid"]) == "lid"
        phone = lid_map.get(jid_user(chat["jid"])) if is_lid else None
        label = relationship_of(display, chat["jid"], chat["kind"], cfg, phone)
        out[chat["jid"]] = (label, display)
    return out


def _is_private(text: str) -> bool:
    """A number, code or address. These repeat, but they are not style."""
    return len(digits(text)) >= 4 or "@" in text or redact(text) != text


def _profile(texts: list[str]) -> dict:
    lengths = [len(t) for t in texts]
    word_counts = [len(words(t)) for t in texts]
    emojis = Counter(e for t in texts for e in EMOJI_RE.findall(t))
    scripts = Counter(dominant_script(t) for t in texts)
    hints = Counter(h for t in texts for h in romanised_hints(t))
    openers = Counter(w[0].lower() for t in texts if (w := words(t)))
    closers = Counter(w[-1].lower() for t in texts if (w := words(t)))
    endings = Counter(
        (t.rstrip()[-1] if t.rstrip() and t.rstrip()[-1] in ".!?" else "none") for t in texts
    )
    latin = [t for t in texts if dominant_script(t) == "latin"]
    short = Counter(t.strip().lower() for t in texts if len(words(t)) <= 3 and t.strip())
    n = len(texts)

    ranked = sorted(texts, key=lambda t: abs(len(t) - statistics.median(lengths)))
    examples = [redact(t) for t in ranked[:12]]

    def share(c: Counter) -> dict[str, float]:
        return {k: round(v / n, 3) for k, v in c.most_common()}

    return {
        "messages": n,
        "chars_median": statistics.median(lengths),
        "words_median": statistics.median(word_counts),
        "words_p90": sorted(word_counts)[int(0.9 * (n - 1))],
        "emoji_message_share": round(sum(1 for t in texts if EMOJI_RE.search(t)) / n, 3),
        "top_emojis": [e for e, _ in emojis.most_common(10)],
        "script_share": share(scripts),
        "romanised_language_hints": dict(hints.most_common()),
        "top_openers": [w for w, _ in openers.most_common(10)],
        "top_closers": [w for w, _ in closers.most_common(10)],
        "ending_punctuation_share": share(endings),
        "latin_starts_capitalised_share": round(
            sum(1 for t in latin if t.lstrip()[:1].isupper()) / len(latin), 3
        )
        if latin
        else None,
        "latin_all_lowercase_share": round(sum(1 for t in latin if t == t.lower()) / len(latin), 3)
        if latin
        else None,
        "frequent_short_replies": [
            s for s, c in short.most_common() if c > 1 and not _is_private(s)
        ][:15],
        "examples_redacted": examples,
    }


def build_profiles(store: Store, cfg: Config) -> dict[str, int]:
    labels = _chat_labels(store, cfg)
    by_scope: dict[str, list[str]] = {"all": []}
    for row in store.conn.execute(
        "SELECT chat_jid, content FROM messages "
        "WHERE from_me = 1 AND deleted = 0 AND content IS NOT NULL AND TRIM(content) != '' "
        "ORDER BY ts_epoch"
    ):
        rel, _ = labels.get(row["chat_jid"], ("direct_other", None))
        text = row["content"]
        by_scope["all"].append(text)
        by_scope.setdefault(rel, []).append(text)
        if rel != "groups":
            by_scope.setdefault("direct", []).append(text)

    computed_at = now_iso()
    sizes = {}
    with store.conn:
        store.conn.execute("DELETE FROM style_profiles")
        for scope, texts in by_scope.items():
            if len(texts) < MIN_MESSAGES:
                continue
            store.conn.execute(
                "INSERT INTO style_profiles (scope, profile, computed_at) VALUES (?, ?, ?)",
                (scope, json.dumps(_profile(texts), ensure_ascii=False), computed_at),
            )
            sizes[scope] = len(texts)
    return sizes


def build_festival_corpus(store: Store, cfg: Config) -> int:
    """Pair each greeting you received with your first reply within 48 hours."""
    labels = _chat_labels(store, cfg)
    pending: dict[str, tuple] = {}
    pairs = []
    for row in store.conn.execute(
        "SELECT chat_jid, id, content, ts, ts_epoch, from_me FROM messages "
        "WHERE deleted = 0 AND content IS NOT NULL AND ts_epoch IS NOT NULL "
        "ORDER BY chat_jid, ts_epoch"
    ):
        jid = row["chat_jid"]
        if not row["from_me"]:
            festival = festival_of(row["content"])
            stale = (
                jid in pending and row["ts_epoch"] - pending[jid][4] > REPLY_WINDOW.total_seconds()
            )
            if festival and (jid not in pending or stale):
                pending[jid] = (row["id"], festival, row["content"], row["ts"], row["ts_epoch"])
            continue
        if jid in pending:
            wish_id, festival, wish, wish_ts, wish_epoch = pending.pop(jid)
            if row["ts_epoch"] - wish_epoch <= REPLY_WINDOW.total_seconds():
                rel = labels.get(jid, ("direct_other", None))[0]
                pairs.append((jid, wish_id, festival, rel, redact(wish), row["content"], wish_ts))

    with store.conn:
        store.conn.execute("DELETE FROM festival_examples")
        store.conn.executemany(
            "INSERT OR REPLACE INTO festival_examples (chat_jid, wish_id, festival, relationship, "
            "wish_text, reply_text, wish_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            pairs,
        )
    return len(pairs)
