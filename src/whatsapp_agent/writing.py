"""Drafts that sound like the owner: how they write to one person, and a check of each draft.

Style is learned only from messages the owner sent. What the owner said, what was observed, what was
learned from their edits and what is only assumed stay apart. Nothing here sends anything.
"""

from __future__ import annotations

import argparse
import difflib
import glob
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from importlib.resources import files
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import insights, pending
from .cleanup import clean, load_chats
from .config import Config
from .insight_check import (
    _DATE_WORD_RE,
    COMMIT_RE,
    HOLD_RE,
    QUESTION_RE,
    REFUSE_RE,
    TENTATIVE_RE,
    YES_RE,
)
from .insight_models import answer_schema
from .insight_provider import JudgeUnavailable, Provider, get_provider
from .store import Store
from .style import _is_private, _profile, relationship_of
from .textutil import EMOJI_RE, dominant_script, romanised_hints, words

RELATIONSHIPS = ("family", "friends", "work", "managers", "leadership")
UPWARD = ("managers", "leadership")
MIN_PERSON = 5  # own messages to one person before their profile counts
MIN_GROUP = 10
MIN_WORDS = 300  # different words of the owner before "never uses" means anything
MANY = 50
SAMPLES = 20
RECENT = 25  # messages of the conversation that a draft may take facts from
MAX_SKILL = 6000
CLOSE_LOOK = 0.6  # below this the draft may not sound like the owner

ANSWER_DAYS = 3  # a later message is hardly the answer to that draft
TYPING_SECONDS = 120
SAME_REPLY = 0.5  # less alike than this is another reply, not an edited draft
MIN_EDITS, MIN_SHARE = 3, 0.6  # a habit has to show in most of the drafts where it could

FORMAL_RE = re.compile(
    r"\b(?:kindly|regards|sincerely|dear (?:sir|madam)|please be informed|as per|do the needful|"
    r"i hope this (?:message|email)|at your earliest convenience|furthermore|regarding the same|revert back)\b",
    re.IGNORECASE,
)
CASUAL_RE = re.compile(
    r"\b(?:bro|bruh|dude|yaar|lol|lmao|wtf|wassup|gonna|wanna|u|ur)\b|([a-z])\1{2,}", re.IGNORECASE
)
PROBLEMS = {
    "masked_text": "it has masked text such as [number]",
    "new_number": "it has a number that is not in the conversation",
    "new_day": "it names a day or date that is not in the conversation",
    "promise": "it promises something",
    "agrees": "it says yes to a request",
    "only_you_know": "it answers something that only the owner can know",
    "answers_nothing": "it does not say which message it answers",
    "too_long": "it is longer than the owner writes",
    "too_formal": "it is more formal than the owner writes",
    "too_casual": "it is too casual for this person",
    "unusual_words": "it uses words the owner never uses",
    "punctuation": "the owner rarely ends a message like this",
    "emoji": "the owner rarely uses emoji here",
    "other_language": "it is not in the language of this chat",
}
FACTS = (
    "masked_text",
    "new_number",
    "new_day",
    "promise",
    "agrees",
    "only_you_know",
    "answers_nothing",
)
INVENTED = ("masked_text", "new_number", "new_day")


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=1000)
    answers: list[str]


class Replies(BaseModel):
    """The answer of the AI."""

    model_config = ConfigDict(extra="forbid")

    replies: list[Reply] = Field(max_length=3)
    question_for_owner: str | None


# ------------------------------------------------------------------ what the owner said


def preferences_path(cfg: Config) -> Path:
    return cfg.store_path.parent / "writing-style.txt"


def load_preferences(cfg: Config) -> list[str]:
    """One preference per line; the owner can edit the file."""
    path = preferences_path(cfg)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def add_preference(cfg: Config, text: str) -> None:
    text = " ".join(text.split())
    if not text:
        raise ValueError("the preference is empty")
    if text not in load_preferences(cfg):
        with preferences_path(cfg).open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(text + "\n")


def load_person(store: Store, one: str) -> dict[str, Any]:
    row = store.conn.execute(
        "SELECT profile FROM writing_people WHERE conversation_id = ?", (one,)
    ).fetchone()
    return json.loads(row["profile"]) if row else {}


def save_person(store: Store, one: str, **changes: Any) -> None:
    with store.conn:
        store.conn.execute(
            "INSERT OR REPLACE INTO writing_people (conversation_id, profile) VALUES (?, ?)",
            (one, json.dumps(load_person(store, one) | changes, ensure_ascii=False)),
        )


def load_skill(cfg: Config) -> tuple[str, str]:
    """The WhatsApp part of the owner's writing skill, and why it is missing if it is."""
    if not cfg.style_skill:
        return "", "no writing skill is set in the config"
    pattern = os.path.expanduser(os.path.expandvars(cfg.style_skill))
    found = [p for p in map(Path, glob.glob(pattern)) if p.is_file()]
    if not found:
        return "", "the writing skill was not found"
    text = max(found, key=lambda p: p.stat().st_mtime).read_text(encoding="utf-8")
    part = re.search(
        rf"^## +{re.escape(cfg.style_section)}\b.*?(?=^## |\Z)", text, re.MULTILINE | re.DOTALL
    )
    if not part:
        return "", f"the writing skill has no part called {cfg.style_section}"
    return part.group(0).strip()[:MAX_SKILL], ""


# ------------------------------------------------------------------ profile of one person


@dataclass
class Voice:
    """How the owner writes to one person, and where that comes from."""

    conversation_id: str
    relationship: str
    relationship_from: str
    basis: str
    texts: list[str]
    vocabulary: set[str]
    observed: dict[str, Any] = field(default_factory=dict)

    @property
    def known(self) -> float:
        """How well this voice is known, from 0 to 1."""
        if self.basis == "this person":
            return 1.0 if len(self.texts) >= MANY else 0.85
        return 0.7 if self.basis == "this group of people" else 0.45


def own_texts(chat: dict[str, Any]) -> list[str]:
    return [m["content"] for m in chat["msgs"] if m["from_me"] and (m["content"] or "").strip()]


def relationship(cfg: Config, store: Store, chat: dict[str, Any]) -> tuple[str, str]:
    """The kind of person, and who said so."""
    if stated := load_person(store, insights.conversation_id(chat)).get("relationship"):
        return stated, "owner"
    phone = chat["phone"] if chat["phone"].isdigit() else None
    label = relationship_of(chat["saved"] or chat["name"], chat["jid"], chat["kind"], cfg, phone)
    return ("unknown", "nobody") if label == "direct_other" else (label, "config")


def voice(cfg: Config, store: Store, chat: dict[str, Any]) -> Voice:
    """This person's own profile, else the one for this kind of person, else a neutral one."""
    label, source = relationship(cfg, store, chat)
    direct = [c for c in load_chats(cfg, store, include_saved=True) if c["kind"] == "direct"]
    vocabulary = {w.casefold() for c in direct for t in own_texts(c) for w in words(t)}
    texts, basis = own_texts(chat), "this person"
    if len(texts) < MIN_PERSON:
        texts, basis = [], "neutral"
        if label != "unknown":
            alike = [c for c in direct if relationship(cfg, store, c)[0] == label]
            texts = [t for c in alike for t in own_texts(c)]
            basis = "this group of people"
            if len(texts) < MIN_GROUP:
                texts, basis = [], "neutral"
    observed = _profile(texts) if texts else {}
    observed.pop("examples_redacted", None)
    one = insights.conversation_id(chat)
    return Voice(one, label, source, basis, texts, vocabulary, observed)


def samples(texts: list[str]) -> list[str]:
    """Recent messages of the owner that hold nothing private."""
    good = [
        t
        for t in dict.fromkeys(" ".join(t.split()) for t in reversed(texts))
        if len(t) <= 200 and not _is_private(t) and not pending.CODE_RE.search(t) and clean(t) == t
    ]
    return good[:SAMPLES][::-1]


def describe(cfg: Config, store: Store, who: Voice) -> dict[str, Any]:
    """The profile for the owner and for the AI. What is known and what is assumed stay apart."""
    skill, missing = load_skill(cfg)
    assumed = []
    if who.relationship == "unknown":
        assumed.append("The relationship is not known.")
    if who.basis != "this person":
        assumed.append(
            f"Fewer than {MIN_PERSON} messages to this person, so their own style is not known."
        )
    if who.basis == "neutral":
        assumed.append("Write short, friendly and neutral: no slang, no emoji, not stiff.")
    elif who.relationship in UPWARD:
        assumed.append("Stay polite and clear with this person.")
    learned = {p["key"]: p for p in patterns(store) + patterns(store, who.conversation_id)}
    return {
        "relationship": who.relationship,
        "relationship_from": who.relationship_from,
        "stated_by_owner": [
            *load_preferences(cfg),
            *load_person(store, who.conversation_id).get("stated", []),
        ],
        "learned_from_edits": [p["habit"] for p in learned.values() if p["active"]],
        "skill": skill or None,
        "skill_missing": missing or None,
        "observed": {
            "from": who.basis,
            "own_messages": len(who.texts),
            "habits": who.observed,
            "samples": samples(who.texts),
        },
        "assumed": assumed,
    }


def profile(cfg: Config, store: Store, one: str) -> dict[str, Any]:
    """How the owner writes to one person."""
    settle_drafts(cfg, store)
    chat = insights.find(cfg, store, one)
    who = voice(cfg, store, chat)
    head = {"conversation_id": who.conversation_id, "contact": clean(chat["saved"] or chat["name"])}
    return head | describe(cfg, store, who)


# ------------------------------------------------------------------ check of one draft


def _facts(text: str, recent: list[Any]) -> list[str]:
    """What the draft says that the conversation does not."""
    seen = " ".join(m["content"] or "" for m in recent).casefold()
    found = []
    if pending.MASK_RE.search(text):
        found.append("masked_text")
    if set(re.findall(r"\d+", pending.MASK_RE.sub("", text))) - set(re.findall(r"\d+", seen)):
        found.append("new_number")
    seen_words = set(re.findall(r"\w+", seen))
    if any(d.casefold() not in seen_words for d in _DATE_WORD_RE.findall(text)):
        found.append("new_day")
    return found


def invented(text: str, chat: dict[str, Any]) -> bool:
    """True if a draft has a number, day or masked part that the conversation does not have."""
    return bool(_facts(text, chat["msgs"][-RECENT:]))


def _ending(text: str) -> str:
    """How a message ends. Two dots are a habit of their own and not a full stop."""
    text = text.rstrip()
    return ".." if text.endswith("..") else text[-1:]


def _style(text: str, who: Voice, chat: dict[str, Any]) -> list[str]:
    found, seen = [], who.observed
    count, own = len(words(text)), " ".join(who.texts)
    if count > max(15, 1.5 * seen.get("words_p90", 20)):
        found.append("too_long")
    if (formal := FORMAL_RE.search(text)) and formal.group().casefold() not in own.casefold():
        found.append("too_formal")
    careful = who.relationship in UPWARD or who.basis == "neutral"
    if careful and CASUAL_RE.search(text) and not CASUAL_RE.search(own):
        found.append("too_casual")
    known = who.vocabulary | {
        w.casefold() for m in chat["msgs"][-RECENT:] for w in words(m["content"] or "")
    }
    long_words = [w for w in words(text) if len(w) > 3]
    strange = [w for w in long_words if w.casefold() not in known]
    if (
        len(who.vocabulary) >= MIN_WORDS
        and len(strange) >= 2
        and len(strange) > len(long_words) / 3
    ):
        found.append("unusual_words")
    if seen:
        end = _ending(text)
        used = sum(_ending(t) == end for t in who.texts) / len(who.texts)
        if end in (".", "!") and used < 0.1:
            found.append("punctuation")
        if EMOJI_RE.search(text) and seen["emoji_message_share"] < 0.03:
            found.append("emoji")
    if chat["msgs"]:
        both = [m["content"] or "" for m in chat["msgs"][-200:]]
        scripts = {dominant_script(t) for t in both} | {"none"}
        hints = {h for t in both for h in romanised_hints(t)}
        if dominant_script(text) not in scripts or romanised_hints(text) - hints:
            found.append("other_language")
    return found


def check_text(
    text: str,
    who: Voice,
    chat: dict[str, Any],
    answers: list[str] | None = None,
    only_owner_knows: bool = False,
) -> dict[str, Any]:
    """Compare a draft with the conversation and with how the owner writes. It is never sent.

    Args:
        text: the draft.
        who: how the owner writes to this person.
        chat: the conversation.
        answers: ids of the messages the AI says it answers; None if nobody said so.
        only_owner_knows: the AI had to ask the owner something before it could answer.
    """
    recent = chat["msgs"][-RECENT:]
    problems = _facts(text, recent)
    holds = HOLD_RE.search(text) is not None
    sentences = [s for s in re.split(r"[.!?,\n]+", text) if s.strip()]
    for s in sentences:
        if COMMIT_RE.search(s) and not any(r.search(s) for r in (HOLD_RE, TENTATIVE_RE, REFUSE_RE)):
            problems.append("promise")
            break
    asked = [m["content"] or "" for m in pending.unanswered(chat, None)]
    if any(YES_RE.search(s) for s in sentences) and any(QUESTION_RE.search(t) for t in asked):
        problems.append("agrees")
    if only_owner_knows and (not holds or "agrees" in problems):
        problems.append("only_you_know")
    theirs = {m["id"] for m in recent if not m["from_me"]}
    if answers is not None and not theirs & set(answers):
        problems.append("answers_nothing")
    style = _style(text, who, chat)
    confidence = round(max(0.0, who.known - 0.15 * len(style)), 2)
    return {
        "text": text,
        "sounds_like_owner": confidence,
        "problems": [{"code": c, "why": PROBLEMS[c]} for c in problems + style],
        # Every draft waits for the owner. This one needs a real look and not only a click.
        "look_closely": confidence < CLOSE_LOOK or bool(set(problems) & set(FACTS)),
    }


def check_draft(cfg: Config, store: Store, one: str, text: str, now: datetime) -> dict[str, Any]:
    """Check a draft for one person, and remember it to learn from what the owner really sends."""
    if not text.strip():
        raise ValueError("the draft is empty")
    chat = insights.find(cfg, store, one)
    who = voice(cfg, store, chat)
    note_draft(store, who.conversation_id, text, now)
    return check_text(text, who, chat) | {
        "waiting_messages": [
            m.shown for m in insights.to_messages(cfg, pending.unanswered(chat, None)[-8:])
        ],
        "skill_missing": load_skill(cfg)[1] or None,
        "next": "Show the draft and its problems to the owner. Only their yes to this exact text counts.",
    }


def suggest(
    cfg: Config, store: Store, one: str, provider: Provider, now: datetime
) -> dict[str, Any]:
    """Draft up to three replies in the owner's style, each with its check. Sends nothing."""
    settle_drafts(cfg, store)
    chat = insights.find(cfg, store, one)
    rows = chat["msgs"][-RECENT:]
    if not rows:
        raise ValueError("there is no message to answer")
    who = voice(cfg, store, chat)
    messages = insights.to_messages(cfg, rows)
    items = [i for i in insights.load_items(store, who.conversation_id) if insights.is_open(i)]
    data = insights.for_ai(
        chat,
        messages,
        {m["id"] for m in pending.unanswered(chat, None)},
        {f"k{n}": i for n, i in enumerate(items, 1)},
        "",
    )
    data["writing"] = describe(cfg, store, who)
    prompt = (files(__package__) / "writing_prompt.md").read_text(encoding="utf-8")
    answer = insights._ask(cfg, store, provider, now, prompt, answer_schema(Replies), data)
    try:
        found = Replies.model_validate_json(answer)
    except ValidationError as exc:
        raise ValueError(f"the AI gave no usable answer: {insights.codes(exc)}") from exc
    ids = {m.ref: m.id for m in messages}
    checked = []
    for r in found.replies:
        answers = [ids[a] for a in r.answers if a in ids]
        result = check_text(r.text, who, chat, answers, bool(found.question_for_owner))
        checked.append({"label": r.label} | result)
        note_draft(store, who.conversation_id, r.text, now)
    return {
        "conversation_id": who.conversation_id,
        "question_for_owner": found.question_for_owner,
        "skill_missing": data["writing"]["skill_missing"],
        "replies": sorted(checked, key=lambda r: r["look_closely"]),
    }


# ------------------------------------------------------------------ learn from edits


def note_draft(store: Store, one: str, text: str, now: datetime) -> None:
    """Keep a draft as the AI wrote it, once, until the owner has answered."""
    text = clean(text)
    with store.conn:
        store.conn.execute(
            "INSERT INTO writing_drafts (conversation_id, draft, shown_at) SELECT ?, ?, ? WHERE NOT "
            "EXISTS (SELECT 1 FROM writing_drafts WHERE conversation_id = ? AND draft = ? "
            "AND outcome IS NULL)",
            (one, text, int(now.timestamp()), one, text),
        )


def _alike(a: str, b: str) -> float:
    one, two = (" ".join(t.split()) for t in (a, b))
    if one == two:
        return 1.0
    left, right = (w.casefold() for w in (one, two))
    return min(0.99, difflib.SequenceMatcher(None, left, right, autojunk=False).ratio())


def settle_drafts(cfg: Config, store: Store, now: datetime | None = None) -> None:
    """Put next to each draft what the owner really sent to that person afterwards."""
    waiting = store.conn.execute("SELECT * FROM writing_drafts WHERE outcome IS NULL").fetchall()
    if not waiting:
        return
    at = (now or datetime.now().astimezone()).timestamp()
    direct = [c for c in load_chats(cfg, store, include_saved=True) if c["kind"] == "direct"]
    chats = {insights.conversation_id(c): c for c in pending.by_person(direct)}
    for row in waiting:
        until = row["shown_at"] + ANSWER_DAYS * 86400
        chat = chats.get(row["conversation_id"], {"msgs": []})
        later = [m for m in chat["msgs"] if row["shown_at"] < (m["ts_epoch"] or 0) <= until]
        first = next((n for n, m in enumerate(later) if m["from_me"]), None)
        final, outcome, settled = None, "other", int(at)
        if first is None:
            if at <= until:
                continue
        else:
            settled = later[first]["ts_epoch"]
            if at - settled < TYPING_SECONDS:  # maybe there is more to come
                continue
            run: list[str] = []
            for m in later[first:]:
                if not m["from_me"] or m["ts_epoch"] - settled > TYPING_SECONDS:
                    break
                run.append(m["content"] or "")
            tries = [clean(" ".join(run[:n])) for n in range(1, len(run) + 1)]
            best = max(tries, key=lambda t: _alike(row["draft"], t))
            score = _alike(row["draft"], best)
            outcome = "same" if score == 1 else "edited" if score >= SAME_REPLY else "other"
            final = None if outcome == "other" else best
        with store.conn:
            store.conn.execute(
                "UPDATE writing_drafts SET final = ?, outcome = ?, settled_at = ? WHERE id = ?",
                (final, outcome, settled, row["id"]),
            )


def _changes(draft: str, final: str) -> dict[str, tuple[str, bool]]:
    """Habit -> its description, and whether the owner did it. Only habits this draft had room for."""
    a, b = words(draft), words(final)
    out = {
        "shorter": ("Write shorter than the first idea.", len(b) <= 0.75 * len(a)),
        "longer": ("Write a little more than the first idea.", len(b) >= 1.33 * len(a)),
        "dots": ("Use '..' between or after thoughts.", ".." in final and ".." not in draft),
    }
    if re.search(r"[^.]\.$", draft):
        out["no_period"] = ("No full stop at the end.", not final.endswith("."))
    if "!" in draft:
        out["no_exclamation"] = ("No exclamation marks.", "!" not in final)
    if EMOJI_RE.search(draft):
        out["no_emoji"] = ("No emoji.", not EMOJI_RE.search(final))
    else:
        out["emoji"] = ("Add an emoji.", bool(EMOJI_RE.search(final)))
    if draft[:1].isupper():
        out["lowercase"] = ("Start in lower case.", final[:1].islower())
    low, new = [w.casefold() for w in a], [w.casefold() for w in b]
    swaps = {}
    for op, i, j, k, m in difflib.SequenceMatcher(None, low, new, autojunk=False).get_opcodes():
        if op == "replace" and j - i == m - k == 1:
            swaps[low[i]] = new[k]
        elif op == "delete" and j - i <= 2:
            swaps |= dict.fromkeys(low[i:j], "")
    for w in set(low):
        out[f"word:{w}"] = (swaps.get(w, ""), w in swaps)
    return out


def patterns(store: Store, one: str | None = None) -> list[dict[str, Any]]:
    """What the owner keeps changing in drafts, over all people or for one person.

    A habit is active only after enough edits, so a single change teaches nothing.
    """
    rows = store.conn.execute(
        "SELECT * FROM writing_drafts WHERE outcome IN ('same', 'edited')"
        + (" AND conversation_id = ?" if one else ""),
        (one,) if one else (),
    ).fetchall()
    room: dict[str, set[tuple[str, int]]] = {}
    did: dict[str, set[tuple[str, int]]] = {}
    text: dict[str, str] = {}
    for r in rows:
        sent = (r["conversation_id"], r["settled_at"])  # two drafts of one answer count once
        for key, (habit, done) in _changes(r["draft"], r["final"]).items():
            room.setdefault(key, set()).add(sent)
            if done and key.startswith("word:"):
                old = key.removeprefix("word:")
                room.setdefault(f"{key}>{habit}", set())
                did.setdefault(f"{key}>{habit}", set()).add(sent)
                text[f"{key}>{habit}"] = (
                    f"Write '{habit}' and not '{old}'." if habit else f"Leave out '{old}'."
                )
            elif done:
                did.setdefault(key, set()).add(sent)
                text[key] = habit
    ignored = store.get_meta("writing_ignored", [])
    assert isinstance(ignored, list)
    out = []
    for key, sent in did.items():
        chances = len(room[key.split(">")[0]])
        out.append(
            {
                "key": key,
                "habit": text[key],
                "edits": len(sent),
                "chances": chances,
                "active": len(sent) >= MIN_EDITS
                and len(sent) / chances >= MIN_SHARE
                and key not in ignored,
                "ignored": key in ignored,
            }
        )
    return sorted(out, key=lambda p: (not p["active"], -p["edits"], p["key"]))


def ignore(store: Store, key: str) -> None:
    """The owner says that this habit is wrong."""
    old = store.get_meta("writing_ignored", [])
    assert isinstance(old, list)
    with store.conn:
        store.set_meta("writing_ignored", sorted({*old, key}))


def reset(store: Store, one: str | None = None) -> int:
    """Forget what was learned from edits, for one person or for all."""
    where, args = (" WHERE conversation_id = ?", (one,)) if one else ("", ())
    with store.conn:
        gone = store.conn.execute(f"DELETE FROM writing_drafts{where}", args).rowcount
        if one is None:
            store.set_meta("writing_ignored", [])
    return gone


# ------------------------------------------------------------------ commands


def _print_reply(n: int, r: dict[str, Any]) -> None:
    print(f"{n}. {r['text']}")
    look = "  LOOK CLOSELY" if r["look_closely"] else ""
    print(f"   sounds like you: {r['sounds_like_owner']:.0%}{look}")
    for p in r["problems"]:
        print(f"   - {p['why']}")


def main(argv: list[str], cfg: Config) -> int:
    for stream in (sys.stdout, sys.stdin):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        prog="whatsapp-agent writing",
        description="How you write to each person, and drafts in that style. It never sends.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("show", help="how you write to one person, and where that comes from")
    p.add_argument("chat")
    p = sub.add_parser("suggest", help="draft replies for one person")
    p.add_argument("chat")
    p = sub.add_parser("check", help="check your own draft")
    p.add_argument("chat")
    p.add_argument("text")
    p = sub.add_parser("relationship", help="say what kind of person this is")
    p.add_argument("chat")
    p.add_argument("kind", help="for example " + ", ".join(RELATIONSHIPS))
    p = sub.add_parser("prefer", help="state a preference, for everybody or for one person")
    p.add_argument("text")
    p.add_argument("--chat")
    p = sub.add_parser("learned", help="what your edits show")
    p.add_argument("--chat")
    p = sub.add_parser("ignore", help="switch off one learned habit, by its key")
    p.add_argument("key")
    p = sub.add_parser("reset", help="forget what was learned from your edits")
    p.add_argument("--chat")
    args = parser.parse_args(argv)
    now = datetime.now().astimezone()
    try:
        with Store(cfg.store_path) as store:
            pending.refresh(cfg, store)
            one = None
            if getattr(args, "chat", None):
                one = insights.conversation_id(insights.find(cfg, store, args.chat))
            if args.cmd == "show":
                print(json.dumps(profile(cfg, store, args.chat), ensure_ascii=False, indent=2))
            elif args.cmd == "suggest":
                found = suggest(cfg, store, args.chat, get_provider(cfg), now)
                for n, r in enumerate(found["replies"], 1):
                    _print_reply(n, r)
                if found["question_for_owner"]:
                    print(f"Question for you: {found['question_for_owner']}")
                if found["skill_missing"]:
                    print(f"Without your writing skill: {found['skill_missing']}")
                print("Nothing was sent.")
            elif args.cmd == "check":
                _print_reply(1, check_draft(cfg, store, args.chat, args.text, now))
            elif args.cmd == "relationship":
                save_person(store, one, relationship=args.kind.strip().lower())
                print("Saved.")
            elif args.cmd == "prefer" and one:
                stated = load_person(store, one).get("stated", [])
                save_person(store, one, stated=[*dict.fromkeys([*stated, args.text.strip()])])
                print("Saved for this person.")
            elif args.cmd == "prefer":
                add_preference(cfg, args.text)
                print(f"Saved. You can edit it in {preferences_path(cfg)}")
            elif args.cmd == "learned":
                settle_drafts(cfg, store)
                rows = patterns(store, one)
                for r in rows:
                    state = "ignored" if r["ignored"] else "used" if r["active"] else "not yet sure"
                    print(
                        f"[{state}] {r['habit']}  ({r['edits']} of {r['chances']})  key: {r['key']}"
                    )
                if not rows:
                    print("Nothing was learned from your edits yet.")
            elif args.cmd == "ignore":
                ignore(store, args.key)
                print("Switched off.")
            else:
                print(f"Forgotten: {reset(store, one)} drafts.")
    except (ValueError, insights.LimitReached, JudgeUnavailable) as exc:
        raise SystemExit(str(exc)) from exc
    return 0
