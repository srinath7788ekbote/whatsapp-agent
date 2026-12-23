"""Pure text helpers: timestamps, JIDs, signals, scripts and redaction. No I/O."""

from __future__ import annotations

import re
from datetime import UTC, datetime

# ---------------------------------------------------------------- timestamps

_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})(\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?")


def parse_ts(value: object) -> datetime | None:
    """Parse the timestamp formats the Go bridge's SQLite driver writes.

    Handles '2026-11-01 10:00:00+05:30', '2026-11-01T10:00:00.123456789Z',
    '2026-11-01 10:00:00 +0000 UTC' and epoch seconds. Returns UTC or None.
    """
    if value is None:
        return None
    if isinstance(value, int | float):
        return datetime.fromtimestamp(float(value), tz=UTC)
    text = str(value).strip()
    m = _TS_RE.match(text)
    if not m:
        return None
    date, clock, frac, offset = m.groups()
    frac = (frac or "")[:7]  # '.' plus at most 6 digits
    if not offset or offset == "Z":
        offset = "+00:00"
    elif ":" not in offset:
        offset = f"{offset[:3]}:{offset[3:]}"
    try:
        return datetime.fromisoformat(f"{date}T{clock}{frac}{offset}").astimezone(UTC)
    except ValueError:
        return None


# ---------------------------------------------------------------- JIDs

_KIND_BY_SERVER = {
    "s.whatsapp.net": "direct",
    "c.us": "direct",
    "lid": "direct",
    "g.us": "group",
    "newsletter": "channel",
    "broadcast": "broadcast",
    "bot": "bot",
}


def jid_user(jid: str | None) -> str:
    """'919876543210:12@s.whatsapp.net' -> '919876543210'."""
    if not jid:
        return ""
    return jid.split("@", 1)[0].split(":", 1)[0].split(".", 1)[0]


def jid_server(jid: str | None) -> str:
    return jid.rsplit("@", 1)[1] if jid and "@" in jid else ""


def chat_kind(jid: str) -> str:
    if jid == "status@broadcast":
        return "status"
    return _KIND_BY_SERVER.get(jid_server(jid), "other")


# ---------------------------------------------------------------- signals

URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>()\"']+")

PROMO_RE = re.compile(
    r"(?i)(\boffers?\b|\bsale\b|\bdiscounts?\b|\bcashback\b|\bcoupons?\b|\bpromo ?code\b|"
    r"\buse code\b|\bdeals?\b|\blimited (?:time|period|stock)\b|\bhurry\b|\bshop now\b|"
    r"\border now\b|\bbuy now\b|\bbook now\b|\bregister now\b|\bapply now\b|"
    r"\bclick (?:here|below|the link)\b|\btap (?:here|below)\b|\bunsubscribe\b|"
    r"\bopt[- ]?out\b|\breply stop\b|\bt&c\b|\bexclusive\b|\blowest price\b|\bbest price\b|"
    r"\b(?:flat|up ?to) (?:(?:rs\.?|inr|₹) ?\d+|\d+ ?(?:%|off\b|percent\b))|\d+ ?% off\b|\bfree delivery\b|\bpre-?approved\b|"
    r"\bloan offer\b|\bearn rewards?\b|\blucky draw\b|\bvalid till\b|"
    r"\bexpires? (?:today|soon|tonight)\b|\bdon'?t miss\b|\bjust for you\b)"
)

# Transactional signals: a chat that carries these is Protected, never Delete.
FINANCIAL_RE = re.compile(
    r"(?i)(\botp\b|one[- ]time password|verification code|\bdebited\b|\bcredited\b|"
    r"\ba/c\b|\bacct\b|\btxn\b|\bneft\b|\bimps\b|\brtgs\b|\bavl\.? bal|"
    r"\bavailable balance\b|\bpolicy (?:no|number)\b|\bpremium (?:is )?due\b|"
    r"\bemi (?:is )?due\b|\bstatement\b)"
)


def promo_hits(text: str | None) -> int:
    return len(PROMO_RE.findall(text or ""))


def has_financial(text: str | None) -> bool:
    return bool(FINANCIAL_RE.search(text or ""))


def has_link(text: str | None) -> bool:
    return bool(URL_RE.search(text or ""))


# ---------------------------------------------------------------- festivals

_GREETING_CUE = re.compile(
    r"(?i)(happy|wish|wishes|wishing|greetings|shubh|subh|shubhechha|hardik|blessings|"
    r"many happy returns|\bhbd\b|merry|शुभ|ಶುಭ|శుభ)"
)

FESTIVALS: dict[str, re.Pattern[str]] = {
    name: re.compile(pattern, re.IGNORECASE)
    for name, pattern in {
        "diwali": r"\b(?:diwali|deepavali|deepawali|dipawali)\b|दिवाली|दीपावली|ದೀಪಾವಳಿ|దీపావళి",
        "ugadi": r"\bugadi\b|\byugadi\b|\bgudi ?padwa\b|ಯುಗಾದಿ|ఉగాది|गुढी ?पाडवा",
        "sankranti": r"\b(?:makar ?)?sankranti\b|\bpongal\b|\blohri\b|ಸಂಕ್ರಾಂತಿ|సంక్రాంతి",
        "holi": r"\bholi\b|होली",
        "ganesh_chaturthi": r"\bganesh(?:a)? chaturthi\b|\bganpati\b|\bvinayaka chaturthi\b",
        "dussehra": r"\bdussehra\b|\bdasara\b|\bvijayadashami\b|\bnavratri\b|ದಸರಾ",
        "raksha_bandhan": r"\braksha ?bandhan\b|\brakhi\b",
        "eid": r"\beid\b",
        "christmas": r"\bchristmas\b|\bxmas\b",
        "new_year": r"\bnew year\b",
        "onam": r"\bonam\b",
        "janmashtami": r"\bjanmashtami\b",
        "birthday": r"\bbirthday\b|\bb'?day\b|\bmany (?:many )?happy returns\b|\bhbd\b",
        "anniversary": r"\banniversary\b",
    }.items()
}


def festival_of(text: str | None) -> str | None:
    """Name of the festival a greeting is for, or None if it is not a greeting."""
    if not text or promo_hits(text):
        return None
    for name, pattern in FESTIVALS.items():
        if pattern.search(text) and (name == "birthday" or _GREETING_CUE.search(text)):
            return name
    return None


# ---------------------------------------------------------------- scripts, emoji

EMOJI_RE = re.compile(
    "[\U0001f1e6-\U0001f1ff\U0001f300-\U0001faff\u2600-\u27bf\u2b50\u2b55\u203c\u2049]"
)

_SCRIPT_RANGES = {
    "devanagari": (0x0900, 0x097F),
    "telugu": (0x0C00, 0x0C7F),
    "kannada": (0x0C80, 0x0CFF),
}

# Romanised words that hint at a language. Hints, not claims.
ROMANISED_HINTS: dict[str, frozenset[str]] = {
    "hindi": frozenset(
        [
            "hai",
            "hain",
            "nahi",
            "nahin",
            "kya",
            "kyun",
            "bhai",
            "acha",
            "accha",
            "achha",
            "haan",
            "theek",
            "thik",
            "bahut",
            "bohot",
            "yaar",
            "kaise",
            "kaisa",
            "mera",
            "tum",
            "aap",
            "raha",
            "rahe",
            "gaya",
            "karo",
        ]
    ),
    "kannada": frozenset(
        [
            "illa",
            "guru",
            "maadi",
            "madi",
            "banni",
            "hegidira",
            "hegiddira",
            "chennagide",
            "chennagi",
            "beda",
            "swalpa",
            "yaake",
            "yenu",
            "houdu",
            "aytu",
            "agide",
            "nimge",
            "nange",
            "namaskara",
        ]
    ),
    "telugu": frozenset(
        [
            "ledu",
            "enti",
            "cheppu",
            "bagunnava",
            "bagunnara",
            "avunu",
            "kaadu",
            "emi",
            "ela",
            "undi",
            "chala",
            "nenu",
            "nuvvu",
            "meeru",
        ]
    ),
    "marathi": frozenset(
        [
            "ahe",
            "aahe",
            "kay",
            "kasa",
            "kashi",
            "mala",
            "tula",
            "bara",
            "hoy",
            "nako",
            "kuthe",
            "zhala",
            "jhala",
            "mhanje",
            "aata",
            "udya",
        ]
    ),
}

_WORD_RE = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?", re.UNICODE)


def dominant_script(text: str) -> str:
    counts = {"latin": 0, **{k: 0 for k in _SCRIPT_RANGES}}
    for ch in text:
        if ch.isascii():
            if ch.isalpha():
                counts["latin"] += 1
            continue
        code = ord(ch)
        for name, (lo, hi) in _SCRIPT_RANGES.items():
            if lo <= code <= hi:
                counts[name] += 1
                break
    best = max(counts, key=lambda k: counts[k])
    return best if counts[best] else "none"


def words(text: str) -> list[str]:
    return _WORD_RE.findall(text)


def romanised_hints(text: str) -> set[str]:
    tokens = {w.lower() for w in words(text) if w.isascii()}
    return {lang for lang, vocab in ROMANISED_HINTS.items() if tokens & vocab}


# ---------------------------------------------------------------- redaction

_EMAIL_RE = re.compile(r"(?i)\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_ACCOUNT_RE = re.compile(
    r"(?i)\b(?:a/c|acct|account|card)\s*(?:no\.?|number)?\s*[:#-]?\s*[x*]*\d{3,}\b|\b[x*]{2,}\d{3,6}\b"
)
_AMOUNT_RE = re.compile(r"(?i)(?:₹|\brs\.?|\binr)\s?\d[\d,]*(?:\.\d+)?")
_PHONE_RE = re.compile(r"(?<!\w)\+?\d[\d\s-]{8,}\d(?!\w)")
_CODE_RE = re.compile(r"(?<!\w)\d{4,8}(?!\w)")


def _link_label(match: re.Match[str]) -> str:
    url = re.sub(r"(?i)^(?:https?://)?(?:www\.)?", "", match.group(0))
    domain = url.split("/", 1)[0].split("?", 1)[0]
    return f"[link:{domain}]" if domain else "[link]"


def redact(text: str | None) -> str:
    """Mask links (keeping the domain), emails, accounts, amounts, numbers and codes."""
    if not text:
        return ""
    out = URL_RE.sub(_link_label, text)
    out = _EMAIL_RE.sub("[email]", out)
    out = _ACCOUNT_RE.sub("[account]", out)
    out = _AMOUNT_RE.sub("[amount]", out)
    out = _PHONE_RE.sub("[number]", out)
    return _CODE_RE.sub("[code]", out)
