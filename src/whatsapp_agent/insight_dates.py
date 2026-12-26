"""Turn the words for a date in a message into a real date, without any AI.

The rule everywhere: if the words can mean two days, the date stays empty and is marked ambiguous.
A wrong date is worse than none.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Windows has no time zone data of its own. India has had no summer time since 1945, so a fixed
# offset is exact there. Another zone needs the `tzdata` package.
FIXED_ZONES = {"Asia/Kolkata": timedelta(hours=5, minutes=30), "UTC": timedelta(0)}

_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
WEEKDAY = r"(?:mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?"
MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_NUMBERS = {
    w: n
    for n, w in enumerate(
        ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
    )
} | {"a": 1, "an": 1}
_COUNT = r"(\d{1,3}|an?|one|two|three|four|five|six|seven|eight|nine|ten)"

_ISO_RE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_NUMERIC_RE = re.compile(r"\b(\d{1,2})([/.-])(\d{1,2})\2(\d{4}|\d{2})\b|\b(\d{1,2})/(\d{1,2})\b")
_DAY_MONTH_RE = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s+)?({MONTH})\b(?:,?\s*(\d{{4}}))?"
)
_MONTH_DAY_RE = re.compile(
    rf"\b({MONTH})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?!\s*(?::|am\b|pm\b))(?:,?\s*(\d{{4}}))?"
)
_DAY_AFTER_RE = re.compile(r"\bday after (?:tomorrow|tmrw|tmw|tom)\b")
_TOMORROW_RE = re.compile(r"\b(?:tomorrow|tommorr?ow|tomorow|tmrw|tmw|tomo|tom|2moro)\b")
_TODAY_RE = re.compile(
    r"\b(?:today|tonight|aaj|eod|cob|end of (?:the )?day|this (?:morning|afternoon|evening))\b"
)
_YESTERDAY_RE = re.compile(r"\byesterday\b")
_WEEKDAY_RE = re.compile(rf"\b(?:(this|next|coming|last)\s+)?({WEEKDAY})\b")
_AFTER_RE = re.compile(
    rf"\b(?:in|within|after)\s+{_COUNT}\s*(day|week|hour|hr|minute|min)s?\b"
    rf"|\b{_COUNT}\s*(day|week|hour|hr|minute|min)s? from now\b"
)
_ORDINAL_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\b(?!\s*(?:week|half|floor|time|one|part))")
# "26-28 Dec" and "Dec 26 to 28" name more than one day.
_RANGE_RE = re.compile(
    rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s*(?:-|\u2013|to)\s*\d{{1,2}}(?:st|nd|rd|th)?\s*(?:of\s+)?{MONTH}\b"
    rf"|\b{MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?\s*(?:-|\u2013|to)\s*\d{{1,2}}\b"
)
# "kal" is yesterday or tomorrow, and "parso" is two days before or after.
_TWO_WAYS_RE = re.compile(r"\b(?:kal|parso|parson)\b")

_CLOCK_RE = re.compile(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.?|p\.m\.?)(?!\w)")
_CLOCK_24_RE = re.compile(r"\b(\d{1,2}):(\d{2})\b")
_BARE_HOUR_RE = re.compile(
    r"(?:\b(?:at|by|around|before|after|till|until)\s+|@\s*)(\d{1,2})\b"
    r"(?!\s*(?:st|nd|rd|th|/|-|days?|weeks?|months?|hours?|hrs?|min|people|" + MONTH + r"))"
)
_EVENING_RE = re.compile(r"\b(?:evening|afternoon|tonight|night|shaam|raat)\b")
_MORNING_RE = re.compile(r"\b(?:morning|subah)\b")
_NOON_RE = re.compile(r"\bnoon\b")


@dataclass(frozen=True)
class When:
    """What the words of a date mean. `day` is empty when they do not say one single day."""

    text: str
    day: date | None = None
    clock: time | None = None
    ambiguous: bool = False


def zone(name: str) -> tzinfo:
    """The time zone with this name.

    Raises:
        ValueError: if this computer does not know it.
    """
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        if name in FIXED_ZONES:
            return timezone(FIXED_ZONES[name], name)
        raise ValueError(f"unknown time zone {name!r} (or the tzdata package is missing)") from exc


def _number(word: str) -> int:
    return int(word) if word.isdigit() else _NUMBERS[word]


def _month(word: str) -> int:
    return next(i for i, name in enumerate(_MONTHS, 1) if name.startswith(word[:3]))


def _make(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:  # 31 February
        return None


def _without_year(month: int, day: int, sent: date) -> date | None:
    """This year's date, or next year's if this year's is long gone."""
    found = _make(sent.year, month, day)
    if found and found < sent - timedelta(days=60):
        return _make(sent.year + 1, month, day)
    return found or _make(sent.year + 1, month, day)


def _weekday(which: str | None, name: str, next_week: bool, sent: date) -> date | None:
    wanted = next(i for i, d in enumerate(_DAYS) if d.startswith(name[:3]))
    ahead = (wanted - sent.weekday()) % 7
    if next_week:
        return sent + timedelta(days=7 - sent.weekday() + wanted)
    if which == "last":
        return sent - timedelta(days=(sent.weekday() - wanted) % 7 or 7)
    if ahead == 0:  # "by Friday", said on a Friday: today or in a week
        return sent + timedelta(days=7) if which == "next" else None
    if which == "next" and sent.weekday() + ahead < 7:
        return None  # "next Friday", said on a Tuesday: people mean either of the two
    return sent + timedelta(days=ahead)


def _ordinal(day: int, sent: date) -> date | None:
    """The next time the month has this day: "by the 5th"."""
    for ahead in range(3):
        month = sent.month - 1 + ahead
        found = _make(sent.year + month // 12, month % 12 + 1, day)
        if found and found >= sent:
            return found
    return None


def _days(text: str, sent: datetime) -> list[date | None]:
    """Every day the text names. None stands for words that name no single day."""
    today, found = sent.date(), []
    small_hours = sent.hour < 4  # "tomorrow", said at 1:00, often means the coming daytime

    def take(pattern: re.Pattern[str]) -> list[re.Match[str]]:
        nonlocal text
        hits = list(pattern.finditer(text))
        text = pattern.sub(" ", text)
        return hits

    next_week = "next week" in text
    found += [None for _ in take(_RANGE_RE)]
    for m in take(_ISO_RE):
        found.append(_make(*map(int, m.groups())))
    for m in take(_NUMERIC_RE):
        first, second = int(m[1] or m[5]), int(m[3] or m[6])
        if first <= 12 and second <= 12 and first != second:
            found.append(None)  # 05/06 is 5 June or 6 May
            continue
        day, month = (first, second) if second <= 12 else (second, first)
        if month > 12:
            found.append(None)
        elif m[4]:
            found.append(_make(int(m[4]) + (2000 if len(m[4]) == 2 else 0), month, day))
        else:
            found.append(_without_year(month, day, today))
    for pattern, d, mo in ((_DAY_MONTH_RE, 1, 2), (_MONTH_DAY_RE, 2, 1)):
        for m in take(pattern):
            day, month = int(m[d]), _month(m[mo])
            found.append(_make(int(m[3]), month, day) if m[3] else _without_year(month, day, today))
    found += [None if small_hours else today + timedelta(days=2) for _ in take(_DAY_AFTER_RE)]
    found += [None if small_hours else today + timedelta(days=1) for _ in take(_TOMORROW_RE)]
    found += [today for _ in take(_TODAY_RE)]
    found += [today - timedelta(days=1) for _ in take(_YESTERDAY_RE)]
    found += [_weekday(m[1], m[2], next_week, today) for m in take(_WEEKDAY_RE)]
    for m in take(_AFTER_RE):
        count, unit = _number(m[1] or m[3]), m[2] or m[4]
        if unit in ("day", "week"):
            found.append(today + timedelta(days=count * (7 if unit == "week" else 1)))
        else:
            found.append((sent + _span(count, unit)).date())
    found += [_ordinal(int(m[1]), today) for m in take(_ORDINAL_RE)]
    found += [None for _ in take(_TWO_WAYS_RE)]
    return found


def _span(count: int, unit: str) -> timedelta:
    return timedelta(hours=count) if unit in ("hour", "hr") else timedelta(minutes=count)


def _clock(text: str, sent: datetime) -> time | None:
    """The time of day, only if it is clear. "At 7" without morning or evening is not."""
    if m := _CLOCK_RE.search(text):
        hour, minute = int(m[1]), int(m[2] or 0)
        if not 1 <= hour <= 12 or minute > 59:
            return None
        return time(hour % 12 + (12 if m[3][0] == "p" else 0), minute)
    if (m := _AFTER_RE.search(text)) and (unit := m[2] or m[4]) not in ("day", "week"):
        return (sent + _span(_number(m[1] or m[3]), unit)).time().replace(second=0, microsecond=0)
    if _NOON_RE.search(text) and "afternoon" not in text:
        return time(12)
    if m := _CLOCK_24_RE.search(text):
        hour, minute = int(m[1]), int(m[2])
    elif m := _BARE_HOUR_RE.search(text):
        hour, minute = int(m[1]), 0
    else:
        return None
    if hour > 23 or minute > 59:
        return None
    if hour > 12 or (hour == 0 and m.re is _CLOCK_24_RE):
        return time(hour, minute)
    if _MORNING_RE.search(text) and 4 <= hour <= 11:
        return time(hour, minute)
    if _EVENING_RE.search(text) and (hour == 12 or 4 <= hour <= 11):
        return time(hour % 12 + 12, minute) if hour != 12 else None
    return None


def resolve(text: str, sent: datetime) -> When:
    """What a date in a message means, seen from the moment the message was sent.

    Args:
        text: only the words for the date, such as "by Friday" or "tomorrow at 7 pm".
        sent: when the message was sent, in the owner's time zone.
    """
    words = " ".join(text.casefold().split())
    clock, days = _clock(words, sent), _days(words, sent)
    if not days and clock:  # "by 5 pm": today, if that is still to come
        ahead = clock > sent.time().replace(tzinfo=None)
        return When(text, sent.date() if ahead else None, clock, not ahead)
    single = days[0] if len(set(days)) == 1 else None
    return When(text, single, clock, single is None)


def has_alternative(message: str, expression: str) -> bool:
    """True for "Friday or Saturday", also when only one of the two was quoted."""
    text, part = message.casefold(), re.escape(expression.casefold().strip())
    other = rf"(?:by |on |next |this |the )*(?:{WEEKDAY}|tomorrow|today|day after|\d{{1,2}}(?:st|nd|rd|th))\b"
    return bool(
        re.search(rf"{part}\s*(?:or|/)\s*{other}", text)
        or re.search(rf"\b{other}\s*(?:or|/)\s*{part}", text)
    )


def words_for(day: date) -> set[str]:
    """Ways to name this day in a summary, so a correct date does not look invented."""
    return {_DAYS[day.weekday()], _MONTHS[day.month - 1], str(day.day), str(day.year)}
