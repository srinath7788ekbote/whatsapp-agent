"""Compare what the AI claims about a conversation with the messages themselves.

Every rule here is fixed code. A claim without support is dropped or made weaker, never stronger:
a promise becomes a maybe, a date is emptied, "answered" goes back to "open". Each change leaves a
short code in the notes. The codes hold no message text, so they are safe in a log.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from . import insight_dates as dates
from .insight_models import Deadline, Found, FoundItem, Item
from .textutil import dominant_script, romanised_hints, words

_APOSTROPHE = str.maketrans({"\u2019": "'", "\u2018": "'"})
_DO = (
    r"(?:send|do|call|share|pay|come|check|bring|book|get|give|let|try|tell|update|finish|reach|be)"
)

# Words of a promise, in English and in romanised Hindi.
COMMIT_RE = re.compile(
    rf"\b(?:i|we)(?:'ll| will| shall)\b|\bill {_DO}\b|\b(?:we're|we are) (?:going to|on it)\b"
    r"|\b(?:i am|i'm|im) (?:going to|gonna|on it|sending|coming|booking|bringing|paying|transferring)\b"
    r"|^\W*(?:(?:yes|ok(?:ay)?|sure|haan|fine)\W+)?will (?!you\b|u\b|it\b|they\b|he\b|she\b|that\b|this\b|there\b)\w+"
    r"|\blet me (?!know\b|see\b)\w+|\bon it\b|\bpromise\b|\bconsider it done\b"
    r"|\b(?:sending|transferring|booking)\b.*\b(?:now|today|tonight|tomorrow)\b"
    r"|\b\w+(?:unga|ungi|oonga|oongi)\b|\b(?:karenge|bhejenge|denge|aayenge|jayenge|milenge)\b"
    r"|\b(?:kar|bhej|de|le|aa|bata)(?:ta|ti) (?:hu|hoon|hun)\b",
    re.IGNORECASE,
)
YES_RE = re.compile(
    r"^\W*(?:yes+|yeah|yep|yup|ya+|sure+|ok(?:ay+|ie|ies)?|k|done|haan|han|ha ?ji|ji|theek|thik|cool|"
    r"definitely|of course|absolutely|no problem|np|fine|perfect|deal)\b",
    re.IGNORECASE,
)
TENTATIVE_RE = re.compile(
    r"\b(?:might|may|maybe|perhaps|probably|possibly|hopefully|try|trying|thinking|not sure|"
    r"if (?:i|we) (?:can|get|find)|if possible|let(?:'s| us| me) see|see if|should be able|planning|"
    r"plan to|was going to|would like|want to|shayad|koshish|dekhta|dekhti|dekhte|dekhunga|sochr?\w*)\b",
    re.IGNORECASE,
)
REFUSE_RE = re.compile(r"\b(?:won'?t|can'?t|cannot|will not|not able|nahi|nai)\b", re.IGNORECASE)
QUESTION_RE = re.compile(
    r"\?|^\W*(?:who|what|when|where|why|how|which|whose|is|are|am|was|were|do|does|did|have|has|had|can|"
    r"could|will|would|shall|should|any|wru|wassp)\b|\b(?:kya|kab|kaha|kahan|kyu|kyun|kaise|kaun|kitna|kitne)\b",
    re.IGNORECASE,
)
RHETORICAL_RE = re.compile(
    r"^\W*(?:why|how) (?:do|does|is|am|are|did)\b.*\b(?:always|never|every ?time|like this)\b"
    r"|^\W*(?:who (?:does that|even|cares)|what is life|why me|seriously)\b",
    re.IGNORECASE | re.DOTALL,
)
_LAUGH_RE = re.compile(
    "[\U0001f602\U0001f923\U0001f605\U0001f606\U0001f639]|\\b(?:lol|lmao|haha+)\\b"
)
# A message that only closes the talk.
_CLOSER_RE = re.compile(
    r"\W*(?:(?:ok(?:ay+)?|cool|great|nice+|perfect|got it|noted|sure|haha+|lol|bye+|welcome|np|"
    r"no (?:problem|worries)|good (?:night|morning|evening|day)|gn|gm|take care|"
    r"(?:many |so many )?th(?:an)?(?:k|n?x)(?:s| ?you| ?u)?(?: (?:a lot|so much|very much|"
    r"for (?:helping|your|the|all|everything)(?: \w+){0,3}))?|ty|dhanyawad|shukriya|bro|bhai|dear|ji|sir|yaar)\W*)+",
    re.IGNORECASE,
)
# "Let me check" keeps a question open.
HOLD_RE = re.compile(
    r"\b(?:let me|i'?ll|will|i will|i'm|im) (?:just )?(?:check|see|ask|confirm|look|get back|tell you|"
    r"let you know|update)\w*|\bget back to\b|\bwait\b|\b(?:one|1|two|2) (?:min|sec)|\bin (?:a )?meeting\b"
    r"|\bcall you (?:later|back)\b|\bruko?\b|\b(?:dekh|check|puch|pooch)\w*(?: (?:ke|kar|karke))? bata\w*",
    re.IGNORECASE,
)
# Finished actions, and the words of a request that each of them can finish. None fits any request.
_DONE: tuple[tuple[str, str | None], ...] = (
    (r"done|completed|finished|sorted|ho gaya|hogaya|kar diya|kardiya", None),
    (
        r"sent|shared|forwarded|mailed|emailed|bhej diya|bhejdiya",
        r"send|sent|shar|forward|mail|file|photo|give|bhej",
    ),
    (r"paid|transferred", r"pay|paid|transfer|send|amount|money|rent|fee|bill"),
    (r"booked", r"book|reserv|hotel|ticket|cab|table|finali[sz]"),
    (r"submitted|uploaded", r"submit|upload|form|send"),
    (r"called|spoke", r"call|speak|talk|ring"),
    (r"delivered|dropped", r"deliver|drop|give|bring"),
)
_NOT_DONE_RE = re.compile(
    r"\?|\b(?:not|yet|nahi|nai|will|can|could|should|would|if|when|once|until|before|almost|have you|did you|"
    r"to be)\b|n't\b|'ll\b|\b(?:dint|didnt|havent|hasnt|cant|wont)\b",
    re.IGNORECASE,
)
URGENT_RE = re.compile(
    r"\b(?:urgent(?:ly)?|asap|emergency|immediately|right now|right away|jaldi|abhi|hospital|accident|"
    r"important|critical|last date|deadline|overdue|as soon as possible)\b",
    re.IGNORECASE,
)
_DATE_WORD_RE = re.compile(
    rf"\b(?:{'|'.join(dates._DAYS)}|{'|'.join(m for m in dates._MONTHS if m != 'may')}|"
    r"today|tonight|tomorrow|yesterday)\b",
    re.IGNORECASE,
)
_CLAUSE_END_RE = re.compile(r"(?<=[.!?;\n])|\bbut\b")
_THANKS_RE = re.compile(r"\bth(?:an)?(?:k|n?x)", re.IGNORECASE)
_SHORT_DAYS = {w: {"tomorrow"} for w in ("tmrw", "tmw", "tomo", "tomorow", "2moro")} | {
    "aaj": {"today", "tonight"},
    "raat": {"tonight"},
    "kal": {"tomorrow", "yesterday"},  # as a word only; the date itself stays open
}
_FAMILY = {"tentative": "commitment", "rhetorical_question": "question"}


@dataclass(frozen=True)
class Msg:
    """One message as the checker needs it. `shown` is the masked text that the AI saw."""

    ref: str
    id: str
    jid: str
    from_me: bool
    sent: datetime
    text: str
    shown: str
    media: str | None = None
    quoted_id: str | None = None

    @property
    def side(self) -> Literal["me", "contact"]:
        return "me" if self.from_me else "contact"


@dataclass
class Checked:
    """What may be saved, and the codes of what was wrong."""

    items: list[tuple[str | None, Item]] = field(default_factory=list)  # with the known item's id
    summary: str | None = None
    withdrawn: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def status(self) -> Literal["valid", "flagged", "rejected"]:
        if self.summary is None and not self.items and self.errors:
            return "rejected"
        flagged = self.errors or any(i.validation == "flagged" for _, i in self.items)
        return "flagged" if flagged else "valid"


class Unsupported(ValueError):
    """The claim has no support in the messages. The text is a code, not a message."""


# ------------------------------------------------------------------ small helpers


def family(kind: str) -> str:
    """A promise and a maybe are the same thing in two strengths, and so are the two questions."""
    return _FAMILY.get(kind, kind)


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.casefold()).split())


def _straight(text: str) -> str:
    return text.translate(_APOSTROPHE)


def _has_quote(quote: str, m: Msg) -> bool:
    wanted, whole = _plain(quote), _plain(m.shown)
    if len(wanted) < 3:
        return quote.strip() != "" and quote.strip() == m.shown.strip()
    return f" {wanted} " in f" {whole} "


def _clause(quote: str, text: str) -> str:
    """The part of the message around the quote, so half a sentence cannot hide a "might"."""
    parts, wanted = _CLAUSE_END_RE.split(text), _plain(quote)
    around = [p for p in parts if wanted and wanted in _plain(p)]
    return around[0] if around else text


def _readable(text: str) -> bool:
    """English or romanised Hindi, the two languages these rules know."""
    return dominant_script(text) in ("latin", "none") and not romanised_hints(text) - {"hindi"}


def is_closer(text: str) -> bool:
    """ "Thanks!", "Ok bro", "Good night": nothing to answer."""
    return len(text) <= 100 and _CLOSER_RE.fullmatch(text) is not None


def says_done(m: Msg, about: str) -> bool:
    """A short message such as "Sent" or "Paid it" that finishes this request."""
    text = _straight(m.text)
    if not text or len(words(text)) > 7 or _NOT_DONE_RE.search(text):
        return False
    return any(
        re.search(rf"\b(?:{done})\b", text, re.IGNORECASE)
        and (fits is None or re.search(rf"\b(?:{fits})", about, re.IGNORECASE))
        for done, fits in _DONE
    )


def only_holds(m: Msg) -> bool:
    """The message answers nothing yet: "let me check", or a question back."""
    text = _straight(m.text).strip()
    return bool(HOLD_RE.search(text)) or text.endswith("?")


# ------------------------------------------------------------------ the check


class _Checker:
    def __init__(self, found: Found, messages: list[Msg], known: dict[str, Item], name: str):
        self.found, self.known = found, known
        self.by_ref = {m.ref: (n, m) for n, m in enumerate(messages)}
        self.place = {m.id: n for n, m in enumerate(messages)}
        self.messages = messages
        seen = " ".join([*(m.shown for m in messages), *(m.text for m in messages), name])
        seen += " " + " ".join(i.description for i in known.values())
        self.seen_words = {w.casefold() for w in re.findall(r"\w+", seen)}
        for short, meant in _SHORT_DAYS.items():
            if short in self.seen_words:
                self.seen_words |= meant
        self.name = name

    # ---- facts in free text

    def invented(self, text: str, allowed: set[str]) -> str | None:
        """A number or day in the AI's own words that nobody wrote."""
        allowed = allowed | self.seen_words
        for number in re.findall(r"\d+", text):
            if not any(re.fullmatch(rf"0*{number}\D*", w) for w in allowed):
                return "invented_number"
        for day in _DATE_WORD_RE.findall(text):
            word = day.casefold()
            if word not in allowed and word[:3] not in allowed:
                return "invented_date"
        return None

    # ---- one item

    def refs(self, names: list[str]) -> list[Msg]:
        found = []
        for name in dict.fromkeys(names):
            if name not in self.by_ref:
                raise Unsupported("unknown_message")
            found.append(self.by_ref[name])
        return [m for _, m in sorted(found, key=lambda pair: pair[0])]

    def item(self, raw: FoundItem) -> Item:
        old = self.known.get(raw.known) if raw.known else None
        if raw.known and old is None:
            raise Unsupported("unknown_item")
        if old and (family(old.type) != family(raw.type) or old.owner != raw.owner):
            raise Unsupported("changed_item")
        sources = self.refs(raw.sources)
        quoted = next((m for m in sources if _has_quote(raw.quote, m)), None)
        if sources and quoted is None:
            raise Unsupported("quote_not_found")
        notes: list[str] = []
        # Without a message of its own an update may close an old item, but not make it stronger.
        kind = old.type if old and not sources else raw.type
        if sources and family(raw.type) == "commitment":
            assert quoted is not None
            kind = self.commitment(raw, sources, quoted, notes)
        elif sources:
            self.author(raw, sources)
            if family(raw.type) == "question":
                kind = self.question(raw, sources, notes)
        due = self.deadline(raw, notes) if raw.due else (old.deadline if old else None)
        allowed = (
            set(dates.words_for(due.normalized_date)) if due and due.normalized_date else set()
        )
        if code := self.invented(raw.description, allowed):
            raise Unsupported(code)
        ids = [m.id for m in sources]
        if raw.due and due and due.source_message_id not in ids:
            ids.append(due.source_message_id)
        if old:
            ids = [*old.source_message_ids, *(i for i in ids if i not in old.source_message_ids)]
        item = Item(
            type=kind,
            description=" ".join(raw.description.split()),
            owner=raw.owner,
            response=raw.response,
            status=raw.status,
            priority=raw.priority,
            confidence=raw.confidence,
            deadline=due,
            source_message_ids=ids,
            notes=notes,
        )
        self.settle(item, raw, old)
        self.response(item, raw, sources)
        if family(item.type) == "question" and item.response in ("answered", "not_required"):
            item.status = "done"
        self.priority(item)
        if item.type == "tentative" or raw.owner == "unclear":
            item.confidence = min(item.confidence, 0.6)
        return item

    def author(self, raw: FoundItem, sources: list[Msg]) -> None:
        """A question or request to me must come from the contact, and the other way round."""
        if raw.type not in ("question", "request") or raw.owner == "unclear":
            return
        if not any(m.side != raw.owner for m in sources):
            raise Unsupported("wrong_owner")

    def question(self, raw: FoundItem, sources: list[Msg], notes: list[str]) -> Any:
        asked = [m for m in sources if raw.owner == "unclear" or m.side != raw.owner]
        if all(is_closer(m.text) for m in asked if m.text):
            raise Unsupported("not_a_question")
        if raw.type == "question" and all(
            RHETORICAL_RE.search(m.text) and _LAUGH_RE.search(m.text) for m in asked
        ):
            notes.append("rhetorical")
            return "rhetorical_question"
        if not any(QUESTION_RE.search(_straight(m.text)) for m in asked if m.text):
            notes.append("no_question_words")
        return raw.type

    def commitment(self, raw: FoundItem, sources: list[Msg], quoted: Msg, notes: list[str]) -> Any:
        """The person who promises must have written it, in words that promise something."""
        own = [m for m in sources if m.side == raw.owner]
        if not own:
            raise Unsupported("wrong_owner")
        said = quoted if quoted in own else own[-1]
        text = _straight(said.text)
        part = _clause(raw.quote, text) if said is quoted else text
        if REFUSE_RE.search(part):
            raise Unsupported("refused_not_promised")
        if raw.type == "tentative":
            return "tentative"
        if TENTATIVE_RE.search(part) or part.strip().endswith("?"):
            notes.append("only_tentative")
            return "tentative"
        if COMMIT_RE.search(part):
            return "commitment"
        asked = any(
            m.side != raw.owner and self.place[m.id] < self.place[said.id]
            for m in (sources if len(sources) > 1 else self.before(said))
        )
        if YES_RE.search(text) and asked and not _THANKS_RE.search(text):
            return "commitment"
        if _readable(text):
            raise Unsupported("no_promise_in_words")
        notes.append("language_not_checked")
        return "tentative"

    def before(self, m: Msg) -> list[Msg]:
        at = self.place[m.id]
        return self.messages[max(0, at - 1) : at]

    def deadline(self, raw: FoundItem, notes: list[str]) -> Deadline | None:
        """Work the date out from the words in the message. The AI's own date only gets compared."""
        assert raw.due is not None
        if raw.due.message not in self.by_ref:
            notes.append("date_without_source")
            return None
        m = self.by_ref[raw.due.message][1]
        # Years and other numbers were masked for the AI, so [code] stands for digits.
        pattern = r"\s+".join(
            r"\d{4,8}\W?" if part.startswith("[code]") else re.escape(part)
            for part in raw.due.text.split()
        )
        real = re.search(rf"(?<!\w){pattern}(?!\w)", m.text, re.IGNORECASE)
        if real is None:
            notes.append("date_not_in_message")
            return None
        when = dates.resolve(real.group(0), m.sent)
        ambiguous = when.ambiguous or dates.has_alternative(m.text, real.group(0))
        day = None if ambiguous else when.day
        if raw.due.date and raw.due.date != (day.isoformat() if day else None):
            notes.append("date_corrected" if day else "invented_date_dropped")
        stamp = None
        if day and when.clock:
            stamp = datetime.combine(day, when.clock, tzinfo=m.sent.tzinfo)
        return Deadline(
            original_text=real.group(0) if day else raw.due.text,
            normalized_date=day,
            time=f"{when.clock:%H:%M}" if when.clock else None,
            timestamp=stamp,
            timezone=str(m.sent.tzinfo),
            is_ambiguous=day is None,
            source_message_id=m.id,
        )

    # ---- what happened afterwards

    def later(self, item: Item) -> list[Msg]:
        """Messages after the item came up. An item from an older window has only later ones."""
        start = self.place.get(item.source_message_ids[0], -1)
        return self.messages[start + 1 :]

    def settle(self, item: Item, raw: FoundItem, old: Item | None) -> None:
        by = self.refs(raw.settled_by)
        after = {m.id for m in self.later(item)}
        good = [m for m in by if m.id in after]
        if len(good) < len(by):
            item.notes.append("settled_before_it_began")
        if item.status == "done":
            promises = [
                m for m in good if COMMIT_RE.search(_straight(m.text)) and not says_done(m, "")
            ]
            about = f"{item.description} {raw.quote}"
            if good and len(promises) == len(good) and not any(says_done(m, about) for m in good):
                item.status = "pending"
                item.notes.append("only_promised_not_done")
                good = []
            elif not good and not (old and old.status == "done"):
                item.status = "uncertain"
                item.notes.append("no_proof_of_done")
        if old and old.status == "done" and item.status == "pending":
            newest = max((self.place.get(i, -1) for i in old.settled_by_message_ids), default=-1)
            if not any(self.place.get(i, -1) > newest for i in item.source_message_ids):
                item.status = "done"  # nothing new was said since it was finished
                item.notes.append("already_done")
        kept = old.settled_by_message_ids if old else []
        item.settled_by_message_ids = [*kept, *(m.id for m in good if m.id not in kept)]

    def response(self, item: Item, raw: FoundItem, sources: list[Msg]) -> None:
        """Whether I owe an answer, judged together with everything that came later."""
        if item.type in ("commitment", "tentative"):
            waits = item.owner == "contact" and item.status in ("pending", "uncertain")
            item.response = "waiting" if waits else "not_required"
            return
        if item.type == "rhetorical_question":
            if item.response in ("required", "recommended"):
                item.response = "uncertain"
                item.notes.append("rhetorical_needs_no_answer")
            return
        if item.owner == "contact":
            open_still = item.status in ("pending", "uncertain") and item.response != "answered"
            item.response = "waiting" if open_still else "answered"
            return
        if item.type in ("event", "information") and item.response in (
            "required",
            "answered",
            "waiting",
        ):
            item.response = "recommended" if item.response == "required" else "not_required"
            item.notes.append("nothing_was_asked")
        texts = [m for m in sources if m.text]
        if texts and all(is_closer(m.text) for m in texts):
            if item.response not in ("not_required", "answered"):
                item.response = "not_required"
                item.notes.append("thanks_needs_no_reply")
            return
        mine = [m for m in self.later(item) if m.from_me]
        answers = [m for m in mine if not only_holds(m)]
        if item.response == "answered":
            named = [m for m in self.refs(raw.settled_by) if m in mine] or (mine if sources else [])
            if not mine and sources:
                item.response = "required"
                item.notes.append("no_answer_found")
            elif item.type == "question" and named and all(only_holds(m) for m in named):
                item.response = "recommended"
                item.notes.append("only_a_first_answer")
        elif item.response in ("required", "recommended"):
            direct = [m for m in answers if m.quoted_id in item.source_message_ids]
            agreed = [m for m in answers if item.type == "request" and YES_RE.search(m.text)]
            if direct or item.status == "done":
                item.response = "answered"
                item.notes.append("answer_found")
            elif agreed or answers:
                item.response = "answered" if agreed else "uncertain"
                item.notes.append("answer_found" if agreed else "you_wrote_later")
        if "no_question_words" in item.notes and item.response == "required":
            item.response = "uncertain"

    def priority(self, item: Item) -> None:
        if item.priority != "high":
            return
        places = [self.place[i] for i in item.source_message_ids if i in self.place]
        words_say_so = any(URGENT_RE.search(self.messages[n].text) for n in places)
        due = item.deadline.normalized_date if item.deadline else None
        soon = due and (due - self.messages[-1].sent.date()).days <= 1
        if not (words_say_so or soon):
            item.priority = "normal"
            item.notes.append("not_urgent_in_words")

    # ---- the whole answer

    def finish_with_later_messages(self, items: list[Item]) -> None:
        """ "Sent." after "Can you send the file?" closes it, also when the AI missed that."""
        tasks = [i for i in items if i.type in ("request", "commitment")]
        # Judge all of them as they stood before, or the first one would hide from the second.
        open_before = [i for i in tasks if i.status == "pending"]
        for item in open_before:
            quotes = [
                self.messages[self.place[i]].text
                for i in item.source_message_ids
                if i in self.place
            ]
            about = " ".join([item.description, *quotes])
            done = [m for m in self.later(item) if m.side == item.owner and says_done(m, about)]
            if not done:
                continue
            same_time = [
                other
                for other in tasks
                if other.owner == item.owner
                and (other in open_before or done[0].id in other.settled_by_message_ids)
                and self.place.get(other.source_message_ids[0], -1) < self.place[done[0].id]
                and not set(other.source_message_ids) & set(item.source_message_ids)
                and says_done(done[0], other.description)
            ]
            # With two open things, a bare "Done" does not say which one.
            item.status = "uncertain" if same_time else "done"
            item.notes.append("maybe_done_later" if same_time else "done_later")
            if not same_time:
                item.settled_by_message_ids.append(done[0].id)
                if item.response in ("required", "recommended", "uncertain"):
                    item.response = "answered"

    def missed_questions(self, items: list[Item], new: set[str]) -> list[Item]:
        """A question at the end that the AI did not mention is kept as "not sure"."""
        used = {i for item in [*items, *self.known.values()] for i in item.source_message_ids}
        last_mine = max((n for n, m in enumerate(self.messages) if m.from_me), default=-1)
        return [
            Item(
                type="question",
                description="A question that still has to be read",
                owner="me",
                response="uncertain",
                status="uncertain",
                priority="normal",
                confidence=0.3,
                source_message_ids=[m.id],
                notes=["found_by_rule"],
            )
            for m in self.messages[last_mine + 1 :]
            if "?" in m.text
            and m.id in new
            and m.id not in used
            and not _LAUGH_RE.search(m.text)
            and len(words(m.text)) > 1
        ][-3:]

    def run(self, new: set[str]) -> Checked:
        out = Checked()
        for number, raw in enumerate(self.found.items, 1):
            try:
                old = self.known.get(raw.known or "")
                out.items.append((old.id if old else None, self.item(raw)))
            except Unsupported as exc:
                out.errors.append(f"item {number}: {exc}")
        # Open items that the AI did not mention can be finished by a later message all the same.
        named = {one for one, _ in out.items} | {
            self.known[k].id for k in self.found.withdrawn if k in self.known
        }
        rest = [i.model_copy(deep=True) for i in self.known.values() if i.id not in named]
        before = [i.model_copy(deep=True) for i in rest]
        self.finish_with_later_messages([*(i for _, i in out.items), *rest])
        out.items += [(i.id, i) for i, old in zip(rest, before, strict=True) if i != old]
        out.items += [(None, i) for i in self.missed_questions([i for _, i in out.items], new)]
        for _, item in out.items:
            if item.notes:
                item.validation = "flagged"
        for ref in self.found.withdrawn:
            if ref in self.known:
                out.withdrawn.append(self.known[ref].id)
            else:
                out.errors.append("withdrawn: unknown_item")
        allowed: set[str] = set()
        for item in [*self.known.values(), *(i for _, i in out.items)]:
            if item.deadline and item.deadline.normalized_date:
                allowed |= dates.words_for(item.deadline.normalized_date)
        if code := self.invented(self.found.summary, allowed):
            out.errors.append(f"summary: {code}")
        else:
            out.summary = " ".join(self.found.summary.split())
        return out


def check(
    found: Found,
    messages: list[Msg],
    known: dict[str, Item] | None = None,
    name: str = "",
    new: set[str] | None = None,
) -> Checked:
    """Test every claim against the messages.

    Args:
        found: the AI's answer, already in the right shape.
        messages: the messages the AI saw, oldest first.
        known: open items from earlier, by the k-number the AI saw.
        name: the contact's name, which a summary may use.
        new: ids of the messages that were not analysed before; all of them by default.
    """
    new = {m.id for m in messages} if new is None else new
    return _Checker(found, messages, known or {}, name).run(new)
