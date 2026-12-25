"""Live alerts: they wait, ask Claude little, offer a reply, and never send one."""

from __future__ import annotations

import ast
import inspect
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import AMMA, BANK, GROUP_ACTIVE, RAVI_LID, SHOP
from test_pending import add, ready  # noqa: F401 - the same synthetic phone

from whatsapp_agent import alerts, pending
from whatsapp_agent.store import Store
from whatsapp_agent.watch import JudgeUnavailable

SENT = datetime.fromisoformat("2026-11-02 09:00:00+05:30")  # what add() uses
ASK = "He asks if you can join the trip on Sunday."
YES, NO = (
    {"label": "Say yes", "text": "Yes, count me in"},
    {"label": "Say no", "text": "Sorry & no"},
)


class FakeClaude:
    def __init__(self, needs=True, replies=(YES, NO)):
        self.answer = {"needs_reply": needs, "ask": ASK, "replies": list(replies)}
        self.seen = []

    def __call__(self, data):
        self.seen.append(data)
        return self.answer


def check(cfg, claude, minutes=16, state=None):
    """One look at the messages, some minutes after they came. Returns the pop-ups."""
    shown = []
    state = state or alerts.load_state(cfg) or {"since": int(SENT.timestamp()) - 1}
    with Store(cfg.store_path) as store:
        pending.refresh(cfg, store)
        alerts.check(cfg, store, state, SENT + timedelta(minutes=minutes), claude, shown.append)
    return shown


def parts(xml):
    root = ET.fromstring(xml)
    return [t.text for t in root.iter("text")], {
        a.get("content"): a.get("arguments") for a in root.iter("action")
    }


def test_the_alert_talks_like_an_assistant_and_offers_replies(ready):  # noqa: F811
    add(ready, RAVI_LID, "Trip on Sunday, are you in?")
    (xml,) = check(ready, FakeClaude())
    texts, buttons = parts(xml)
    assert texts[0] == "Hey Asha, Ravi Kumar needs a reply"
    assert texts[1] == ASK
    assert "Yes, count me in" in texts[2] and "Sorry & no" in texts[2]  # the exact words
    assert list(buttons) == ["Say yes", "Say no", "Write my own", "Not now"]
    link = urlsplit(buttons["Say no"])
    assert (link.scheme, link.netloc) == ("whatsapp", "send")
    assert parse_qs(link.query) == {"phone": ["919800000006"], "text": ["Sorry & no"]}


def test_it_waits_a_quarter_of_an_hour_and_an_answer_stops_it(ready):  # noqa: F811
    add(ready, RAVI_LID, "Are you in?")
    claude = FakeClaude()
    assert check(ready, claude, minutes=14) == []
    add(ready, RAVI_LID, "Yes!", key="P2", from_me=1, at="2026-11-02 09:10:00+05:30")
    assert check(ready, claude) == [] and claude.seen == []


def test_each_message_is_judged_once(ready):  # noqa: F811
    add(ready, RAVI_LID, "Are you in?")
    claude = FakeClaude()
    assert len(check(ready, claude)) == 1
    assert check(ready, claude, minutes=60) == [] and len(claude.seen) == 1
    add(ready, RAVI_LID, "Hello?", key="P2", at="2026-11-02 10:30:00+05:30")
    assert len(check(ready, claude, minutes=120)) == 1


def test_no_alert_when_nothing_is_needed(ready):  # noqa: F811
    add(ready, AMMA, "Ok, good night")
    claude = FakeClaude(needs=False)
    assert check(ready, claude) == [] and len(claude.seen) == 1
    assert check(ready, claude, minutes=60) == [] and len(claude.seen) == 1


def test_ads_banks_and_old_messages_never_reach_claude(ready):  # noqa: F811
    add(ready, SHOP, "Mega sale! Flat 50% off, shop now")
    add(ready, BANK, "Your statement is ready", key="P2")
    claude = FakeClaude()
    assert check(ready, claude) == [] and claude.seen == []


def test_claude_sees_masked_text_only(ready):  # noqa: F811
    add(ready, AMMA, "Call 98765 43210. OTP is 771133")
    claude = FakeClaude()
    check(ready, claude)
    assert "43210" not in str(claude.seen) and "771133" not in str(claude.seen)
    assert claude.seen[0]["owner"] == "Asha" and "style" in claude.seen[0]


def test_nothing_happens_at_night_and_it_comes_in_the_morning(ready):  # noqa: F811
    add(ready, RAVI_LID, "Are you in?", at="2026-11-02 21:50:00+05:30")
    claude = FakeClaude()
    assert check(ready, claude, minutes=14 * 60) == [] and claude.seen == []  # 23:00
    assert len(check(ready, claude, minutes=23 * 60 + 5)) == 1  # 08:05


def test_daily_limit(ready, monkeypatch):  # noqa: F811
    monkeypatch.setattr(alerts, "MAX_CALLS_PER_DAY", 1)
    add(ready, RAVI_LID, "Are you in?")
    add(ready, AMMA, "Can you call me?", key="P2")
    claude = FakeClaude()
    assert len(check(ready, claude)) == 1 and check(ready, claude) == []
    assert len(claude.seen) == 1


@pytest.mark.parametrize(
    "text", ["Pay at https://evil.example", "My number is [number]", "x" * 101, " "]
)
def test_a_reply_that_cannot_be_right_is_not_offered(ready, text):  # noqa: F811
    add(ready, RAVI_LID, "Are you in?")
    (xml,) = check(ready, FakeClaude(replies=[{"label": "Send", "text": text}]))
    texts, buttons = parts(xml)
    assert list(buttons) == ["Write my own", "Not now"] and len(texts) == 2
    assert "text=" not in buttons["Write my own"]


def test_a_group_alert_has_no_reply_button(ready):  # noqa: F811
    add(ready, GROUP_ACTIVE, "@919800000000 are you coming?", sender="919822222222")
    (xml,) = check(ready, FakeClaude())
    texts, buttons = parts(xml)
    assert texts[0] == "Hey Asha, Trek Crew needs a reply" and list(buttons) == ["Not now"]


def test_text_from_a_message_cannot_add_a_button(ready):  # noqa: F811
    add(ready, RAVI_LID, "Are you in?")
    claude = FakeClaude()
    claude.answer["ask"] = '</text><action content="x" arguments="https://evil.example"/>'
    (xml,) = check(ready, claude)
    assert list(parts(xml)[1]) == ["Say yes", "Say no", "Write my own", "Not now"]
    assert xml.isascii()  # Windows PowerShell reads it from a pipe


def test_a_failed_question_is_tried_again_and_does_not_use_the_limit(ready, monkeypatch):  # noqa: F811
    monkeypatch.setattr(alerts, "MAX_CALLS_PER_DAY", 1)
    add(ready, RAVI_LID, "Are you in?")

    def offline(data):
        raise JudgeUnavailable("offline")

    with pytest.raises(JudgeUnavailable):
        check(ready, offline)
    assert len(check(ready, FakeClaude())) == 1


def test_a_failed_pop_up_is_tried_again(ready):  # noqa: F811
    add(ready, RAVI_LID, "Are you in?")
    state = {"since": int(SENT.timestamp()) - 1}

    def broken(xml):
        raise OSError("no pop-up")

    with Store(ready.store_path) as store:
        pending.refresh(ready, store)
        with pytest.raises(OSError, match="no pop-up"):
            alerts.check(ready, store, state, SENT + timedelta(minutes=16), FakeClaude(), broken)
    assert len(check(ready, FakeClaude())) == 1


def test_the_owner_hears_once_a_day_that_claude_is_not_reachable(ready):  # noqa: F811
    shown, state = [], {"since": 0}
    for hours in (0, 1, 24):
        alerts.warn(ready, state, SENT + timedelta(hours=hours), shown.append)
    assert len(shown) == 2 and "claude auth login" in shown[0]


def test_alerts_cannot_send_or_delete():
    source = inspect.getsource(alerts)
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names |= {str(node.module), *(a.name for a in node.names)}
    assert not names & {"delete_chats", "urllib.request", "http.client", "socket", "requests"}
    assert not names & {"open_draft", "_open_app", "add_rule", "save_notes"}
    assert "bridge_api_url" not in source and "https:" not in source


def answer(cfg, text, at="2026-11-02 09:30:00+05:30", key="R1", jid=RAVI_LID):
    add(cfg, jid, text, key=key, from_me=1, at=at)


def test_your_own_answer_is_remembered_and_shown_to_claude_next_time(ready):  # noqa: F811
    add(ready, RAVI_LID, "Trip on Sunday, are you in?")
    check(ready, FakeClaude())
    answer(ready, "Let me ask at home,")
    answer(ready, "will tell you tonight", key="R2", at="2026-11-02 09:30:40+05:30")
    check(ready, FakeClaude(), minutes=31)  # still typing
    assert alerts.load_replies(ready) == []
    check(ready, FakeClaude(), minutes=35)
    (saved,) = alerts.load_replies(ready)
    assert saved["asked"] == ASK and saved["answer"] == "Let me ask at home, will tell you tonight"

    add(ready, RAVI_LID, "Movie on Friday?", key="P2", at="2026-11-02 10:30:00+05:30")
    add(ready, AMMA, "Can you come on Friday?", key="P3", at="2026-11-02 10:30:00+05:30")
    claude = FakeClaude()
    check(ready, claude, minutes=120)
    shown = {c["chat"]["name"]: c["past_replies"][0] for c in claude.seen}
    assert shown["Ravi Kumar"]["to"] == "this person"
    assert shown["Amma"]["to"] == "someone else"
    assert shown["Amma"]["owner_answered"] == "Let me ask at home, will tell you tonight"


def test_an_answer_is_learned_at_night_too_and_only_once(ready):  # noqa: F811
    add(ready, RAVI_LID, "Are you in?")
    check(ready, FakeClaude())
    answer(ready, "Count me in", at="2026-11-02 23:00:00+05:30")
    for minutes in (14 * 60 + 5, 14 * 60 + 6):
        check(ready, FakeClaude(), minutes=minutes)
    assert [r["times"] for r in alerts.load_replies(ready)] == [1]


def test_the_same_answer_is_counted_and_not_listed_twice(ready):  # noqa: F811
    for _ in range(2):
        alerts.remember(ready, "a", ASK, "Count me in", SENT)
    alerts.remember(ready, "a", ASK, "count me  in", SENT)
    (saved,) = alerts.load_replies(ready)
    assert saved["times"] == 3


@pytest.mark.parametrize(
    "text",
    ["", "x" * 101, "See https://a.example", "Call me on 98765 43210", "The OTP is with me"],
)
def test_private_or_long_answers_are_not_remembered(ready, text):  # noqa: F811
    alerts.remember(ready, "a", ASK, text, SENT)
    assert alerts.load_replies(ready) == []


def test_nothing_is_learned_without_an_alert_or_from_a_group(ready):  # noqa: F811
    add(ready, GROUP_ACTIVE, "@919800000000 are you coming?", sender="919822222222")
    check(ready, FakeClaude())
    answer(ready, "Hello all", jid=GROUP_ACTIVE)
    answer(ready, "Good morning", jid=AMMA, key="R2")
    check(ready, FakeClaude(), minutes=60)
    assert alerts.load_replies(ready) == []


def test_the_owner_can_see_and_forget_an_answer(ready, capsys):  # noqa: F811
    alerts.remember(ready, "a", ASK, "Count me in", SENT)
    alerts.remember(ready, "a", ASK, "Not this time", SENT)
    alerts.show_replies(ready)
    assert "1. Count me in" in capsys.readouterr().out
    alerts.forget_reply(ready, 1)
    assert [r["answer"] for r in alerts.load_replies(ready)] == ["Not this time"]
    with pytest.raises(ValueError, match="no answer"):
        alerts.forget_reply(ready, 2)
