"""Dates in messages: worked out by fixed rules, and left empty when two days are possible."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from whatsapp_agent import insight_dates as dates

IST = dates.zone("Asia/Kolkata")
SATURDAY = datetime(2026, 12, 26, 10, 30, tzinfo=IST)


@pytest.mark.parametrize(
    ("words", "day"),
    [
        ("tomorrow", "2026-12-27"),
        ("by tmrw", "2026-12-27"),
        ("day after tomorrow", "2026-12-28"),
        ("tonight", "2026-12-26"),
        ("by EOD", "2026-12-26"),
        ("by Sunday", "2026-12-27"),
        ("on Mon", "2026-12-28"),
        ("next Monday", "2026-12-28"),
        ("next Saturday", "2027-01-02"),
        ("Friday next week", "2027-01-01"),
        ("next week Friday", "2027-01-01"),
        ("last Friday", "2026-12-25"),
        ("in 3 days", "2026-12-29"),
        ("within two weeks", "2027-01-09"),
        ("26 December 2026", "2026-12-26"),
        ("Jan 5th", "2027-01-05"),
        ("5th of Jan", "2027-01-05"),
        ("30/12", "2026-12-30"),
        ("30-12-2026", "2026-12-30"),
        ("2026-12-30", "2026-12-30"),
        ("by the 5th", "2027-01-05"),
        ("sometime tomorrow", "2026-12-27"),
        ("tomorrow, Sunday", "2026-12-27"),
    ],
)
def test_words_that_name_one_day(words, day):
    found = dates.resolve(words, SATURDAY)
    assert (found.day, found.ambiguous) == (date.fromisoformat(day), False)
    assert found.text == words  # the original words are kept


@pytest.mark.parametrize(
    "words",
    [
        "sometime next week", "next week", "soon", "this weekend", "end of the month", "in a few days",
        "kal", "parso", "05/06", "31 February", "Friday or Saturday", "between Monday and Wednesday",
        "by Saturday", "26-28 Dec", "Dec 26 to 28", "2nd week of January", "whenever you can",
    ],
)  # fmt: skip
def test_vague_words_give_no_date(words):
    found = dates.resolve(words, SATURDAY)
    assert found.day is None and found.ambiguous


def test_next_friday_said_on_a_tuesday_can_mean_two_days():
    assert dates.resolve("next Friday", datetime(2026, 12, 22, 9, tzinfo=IST)).day is None
    assert dates.resolve("Friday", datetime(2026, 12, 22, 9, tzinfo=IST)).day == date(2026, 12, 25)


def test_tomorrow_said_after_midnight_is_not_clear():
    assert dates.resolve("tomorrow", datetime(2026, 12, 26, 1, tzinfo=IST)).ambiguous


@pytest.mark.parametrize(
    ("words", "clock"),
    [
        ("tomorrow at 7 pm", "19:00"),
        ("tomorrow 7.30pm", "19:30"),
        ("Sunday 19:15", "19:15"),
        ("tomorrow evening at 7", "19:00"),
        ("tomorrow morning at 9:30", "09:30"),
        ("tomorrow at noon", "12:00"),
        ("tomorrow at 7", None),  # morning or evening?
        ("tomorrow", None),
        ("in 3 days", None),
        ("26 December", None),
    ],
)
def test_times(words, clock):
    found = dates.resolve(words, SATURDAY)
    assert found.day and (f"{found.clock:%H:%M}" if found.clock else None) == clock


def test_a_time_alone_means_today_only_if_it_is_still_to_come():
    assert dates.resolve("by 5 pm", SATURDAY).day == SATURDAY.date()
    assert dates.resolve("by 9 am", SATURDAY).ambiguous
    soon = dates.resolve("in 2 hours", SATURDAY)
    assert soon.day == SATURDAY.date() and f"{soon.clock:%H:%M}" == "12:30"


def test_the_day_is_counted_in_the_owners_time_zone():
    """20:00 in UTC is already the next day in India."""
    sent = datetime(2026, 12, 26, 20, 0, tzinfo=timezone.utc)  # noqa: UP017 - reads better here
    assert dates.resolve("today", sent.astimezone(IST)).day == date(2026, 12, 27)
    assert dates.resolve("today", sent).day == date(2026, 12, 26)


def test_time_zones():
    assert SATURDAY.utcoffset() == timedelta(hours=5, minutes=30)
    assert str(IST) == "Asia/Kolkata"
    with pytest.raises(ValueError, match="unknown time zone"):
        dates.zone("Mars/Base")


def test_an_alternative_outside_the_quote_is_seen():
    assert dates.has_alternative("I can do Friday or Saturday", "Friday")
    assert dates.has_alternative("I can do Friday or Saturday", "Saturday")
    assert not dates.has_alternative("Send it by Friday or I will be late", "Friday")
