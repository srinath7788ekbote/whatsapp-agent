"""The analysis from new messages to saved items, with invented chats and no real AI."""

from __future__ import annotations

import ast
import inspect
import json
import sqlite3
from datetime import datetime, timedelta

import pytest
from conftest import AMMA, BANK, COURIER, GROUP_ACTIVE, RAVI_LID, SHOP, STRANGER
from test_insight_check import claim, due
from test_pending import add, ready  # noqa: F401 - the same synthetic phone

from whatsapp_agent import (
    cli,
    insight_check,
    insight_dates,
    insight_models,
    insight_provider,
    insights,
    pending,
)
from whatsapp_agent.config import load_config
from whatsapp_agent.insight_provider import JudgeUnavailable, Mock
from whatsapp_agent.store import Store

NOW = datetime.fromisoformat("2026-11-02 12:00:00+05:30")  # a Monday
RAVI_PHONE = "919800000006@s.whatsapp.net"


def say(cfg, key, text, who="them", minute=0, jid=RAVI_LID):
    at = f"2026-11-02 09:{minute:02d}:00+05:30"
    add(cfg, jid, text, key=key, from_me=int(who == "me"), at=at)


def answer(*items, summary="Ravi and I talk.", withdrawn=()):
    return {"summary": summary, "items": list(items), "withdrawn": list(withdrawn)}


class Phone:
    """Analyses one person and shows what is saved."""

    def __init__(self, cfg, jid=RAVI_LID):
        self.cfg, self.one = cfg, insights.chat_id(jid)

    def analyse(self, *answers, again=False, now=NOW):
        mock = Mock(*answers)
        with Store(self.cfg.store_path) as store:
            pending.refresh(self.cfg, store)
            chat = insights.find(self.cfg, store, self.one)
            result = insights.analyse(self.cfg, store, chat, mock, now, again)
        return result, mock.seen

    def view(self, now=NOW):
        with Store(self.cfg.store_path) as store:
            pending.refresh(self.cfg, store)
            return insights.one_conversation(self.cfg, store, self.one, now)

    def open(self, kind="all", now=NOW):
        with Store(self.cfg.store_path) as store:
            return insights.open_items(self.cfg, store, kind, now)["items"]

    def rows(self, table):
        with Store(self.cfg.store_path) as store:
            return [dict(r) for r in store.conn.execute(f"SELECT * FROM {table}")]


@pytest.fixture
def ravi(ready):  # noqa: F811
    """Ravi's chat starts with one old message that asks nothing, so new ones begin at m2."""
    db = sqlite3.connect(ready.bridge_messages_db)
    db.execute("UPDATE messages SET content = 'Reached home' WHERE chat_jid = ?", (RAVI_LID,))
    db.commit()
    db.close()
    return Phone(ready)


HOTEL = [
    "Have you booked the hotel?",
    "Not yet",
    "Can you finalise it by Sunday?",
    "Yes, by Sunday",
]


def hotel(phone):
    for n, text in enumerate(HOTEL):
        say(phone.cfg, f"H{n}", text, "me" if n % 2 else "them", n)
    return answer(
        claim(
            "request", "m4", "finalise it", description="Finalise the hotel",
            response="answered", settled_by=["m5"], due=due("by Sunday", "m4"),
        ),
        claim(
            "commitment", "m4 m5", "Yes, by Sunday", description="Book the hotel",
            due=due("by Sunday", "m4"),
        ),
        summary="Ravi and I plan a hotel. It is not booked yet. I promised to do it by Sunday.",
    )  # fmt: skip


def test_the_hotel_example(ravi):
    assert ravi.analyse(hotel(ravi))[0] == "valid"
    found = ravi.view()
    assert found["contact"]["name"] == "Ravi Kumar" and "hotel" in found["summary"]["text"]
    (promise,) = found["commitments"]
    assert promise["deadline"]["normalized_date"] == "2026-11-08"
    assert promise["source_message_ids"] == ["H2", "H3"]
    assert found["needs_attention"] and found["pending_responses"] == []
    assert found["reply_status"] == "already_answered"
    assert found["validation"] == {"status": "valid", "errors": []}
    assert found["analysis_metadata"]["model"] == "mock"
    # The request and the promise are one task, so the list shows it once.
    (task,) = ravi.open()
    assert task["description"] == "Book the hotel" and task["owner"] == "me"
    insight_models.ConversationInsight.model_validate(
        {k: v for k, v in found.items() if k not in ("analysed", "messages_not_analysed_yet")}
    )


def test_every_item_leads_back_to_its_messages(ravi):
    ravi.analyse(hotel(ravi))
    links = {(r["chat_jid"], r["message_id"], r["role"]) for r in ravi.rows("insight_sources")}
    assert links == {
        (RAVI_LID, "H2", "source"),
        (RAVI_LID, "H3", "source"),
        (RAVI_LID, "H3", "settled"),
    }


def test_13_the_same_messages_are_not_analysed_or_listed_twice(ravi):
    first = hotel(ravi)
    ravi.analyse(first)
    before = ravi.rows("insight_items")
    result, asked = ravi.analyse(first)
    assert result == "up to date" and asked == []  # not even a question to the AI
    # Read again on purpose, and with other words from the AI: still the same two items.
    second = json.loads(json.dumps(first))
    second["items"][1]["description"] = "Book a hotel room"
    ravi.analyse(second, again=True, now=NOW + timedelta(hours=1))
    after = ravi.rows("insight_items")
    assert {r["item_id"] for r in after} == {r["item_id"] for r in before} and len(after) == 2


def test_a_new_message_goes_with_context_and_closes_the_open_item(ravi):
    ravi.analyse(hotel(ravi))
    say(ravi.cfg, "H4", "Booked", "me", 30)
    _, (asked,) = ravi.analyse(answer())  # the AI does not even mention it
    assert [m["text"] for m in asked["messages"] if m["new"]] == ["Booked"]
    assert "Not yet" in [m["text"] for m in asked["messages"]]
    assert {i["description"] for i in asked["open_items"]} == {
        "Finalise the hotel",
        "Book the hotel",
    }
    assert ravi.open() == [] and not ravi.view()["needs_attention"]
    done = {
        i["description"]: i["status"]
        for i in [*ravi.view()["intents"], *ravi.view()["commitments"]]
    }
    assert done == {"Finalise the hotel": "done", "Book the hotel": "done"}


def test_new_context_can_change_the_reading(ravi):
    say(ravi.cfg, "A", "Can you bring the drill?")
    ravi.analyse(answer(claim("request", "m2", "bring the drill", description="Bring the drill")))
    assert len(ravi.open("responses")) == 1
    say(ravi.cfg, "B", "Sorry, wrong chat", minute=5)
    ravi.analyse(answer(withdrawn=["k1"]))
    assert ravi.open() == []
    (item,) = ravi.view()["intents"]
    assert item["status"] == "cancelled" and item["notes"] == ["withdrawn_after_more_messages"]


def test_a_conversation_starts_with_its_latest_messages_and_then_reads_each_one_once(
    ravi, monkeypatch
):
    monkeypatch.setattr(insights, "FIRST_LOOK", 3)
    monkeypatch.setattr(insights, "NEW_AT_ONCE", 4)
    for n in range(5):
        say(ravi.cfg, f"A{n}", f"line {n}", minute=n)
    _, (first,) = ravi.analyse(answer())
    assert [m["text"] for m in first["messages"]] == ["line 2", "line 3", "line 4"]
    for n in range(6):
        say(ravi.cfg, f"B{n}", f"more {n}", minute=10 + n)
    _, asked = ravi.analyse(answer(), answer())
    new = [[m["text"] for m in a["messages"] if m["new"]] for a in asked]
    assert new == [[f"more {n}" for n in range(4)], ["more 4", "more 5"]]


def test_an_edited_or_revoked_message_is_read_again(ravi):
    say(ravi.cfg, "A", "Can you bring the drill?")
    ravi.analyse(answer(claim("request", "m2", "bring the drill")))
    db = sqlite3.connect(ravi.cfg.bridge_messages_db)
    db.execute("UPDATE messages SET deleted_at = '2026-11-02 10:00:00+05:30' WHERE id = 'A'")
    db.commit()
    db.close()
    assert ravi.view()["intents"] == []  # its only source is gone
    assert len(ravi.analyse(answer())[1]) == 1


def test_both_whatsapp_ids_of_a_person_are_one_conversation(ravi):
    db = sqlite3.connect(ravi.cfg.bridge_messages_db)
    db.execute("INSERT INTO chats (jid, name) VALUES (?, 'Ravi')", (RAVI_PHONE,))
    db.commit()
    db.close()
    say(ravi.cfg, "A", "Can you bring the drill?")
    say(ravi.cfg, "B", "Brought it already", "me", 5, RAVI_PHONE)
    _, (asked,) = ravi.analyse(answer())
    assert [m["from"] for m in asked["messages"]] == ["contact", "contact", "me"]
    assert ravi.view()["conversation_id"] == Phone(ravi.cfg, RAVI_PHONE).view()["conversation_id"]


# ------------------------------------------------------------------ bad answers


@pytest.mark.parametrize(
    "bad",
    [
        "no JSON at all",
        '{"summary": "cut off", "items": [',
        '{"summary": "x"}',
        json.dumps(answer(claim("request", "m2", "drill") | {"confidence": 7})),
        json.dumps(answer(claim("request", "m2", "drill") | {"type": "order"})),
    ],
)
def test_15_a_malformed_answer_is_thrown_away_and_noted(ravi, bad):
    say(ravi.cfg, "A", "Can you bring the drill?")
    assert ravi.analyse(bad)[0] == "rejected"
    assert ravi.rows("insight_items") == [] and ravi.view()["analysed"] is False
    (run,) = ravi.rows("insight_runs")
    assert run["status"] == "rejected" and "drill" not in run["errors"]
    assert ravi.analyse(answer())[0] != "up to date"  # the messages are still waiting


def test_an_answer_without_any_support_saves_nothing(ravi):
    say(ravi.cfg, "A", "Hello")
    lie = answer(claim("request", "m2", "pay the loan"), summary="Ravi wants 9000 rupees.")
    assert ravi.analyse(lie)[0] == "rejected" and ravi.rows("insight_items") == []


def test_supported_items_are_kept_when_others_are_thrown_away(ravi):
    say(ravi.cfg, "A", "Can you bring the drill?")
    result, _ = ravi.analyse(
        answer(
            claim("request", "m2", "bring the drill"), claim("commitment", "m2", "bring the drill")
        )
    )
    found = ravi.view()
    assert result == "flagged" and len(found["intents"]) == 1 and found["commitments"] == []
    assert found["validation"] == {"status": "flagged", "errors": ["item 2: wrong_owner"]}


def test_after_three_useless_answers_it_waits_for_a_new_message(ravi):
    say(ravi.cfg, "A", "Hello there")
    for _ in range(3):
        ravi.analyse("nonsense")

    def waiting():
        with Store(ravi.cfg.store_path) as store:
            pending.refresh(ravi.cfg, store)
            due_now = insights.due_for_analysis(ravi.cfg, store, 7, NOW)
            return ravi.view()["conversation_id"] in map(insights.conversation_id, due_now)

    assert not waiting()
    say(ravi.cfg, "B", "Anyone?", minute=9)
    assert waiting()


def test_no_answer_saves_nothing_and_does_not_use_the_limit(ravi):
    say(ravi.cfg, "A", "Hello there")
    with pytest.raises(JudgeUnavailable):
        ravi.analyse(JudgeUnavailable("offline"))
    assert ravi.rows("insight_runs") == []
    with Store(ravi.cfg.store_path) as store:
        assert insights.calls_today(store, NOW) == 0


def test_the_second_look_is_off_by_default_and_can_only_drop(ravi, monkeypatch):
    say(ravi.cfg, "A", "I might bring the drill", "me")
    maybe = answer(claim("commitment", "m2", "bring the drill"))
    assert len(ravi.analyse(maybe)[1]) == 1 and len(ravi.view()["commitments"]) == 1
    monkeypatch.setenv("WHATSAPP_AGENT_VERIFY", "1")
    strict = Phone(load_config(ravi.cfg.source_path), AMMA)
    say(strict.cfg, "B", "I might bring the cake", "me", jid=AMMA)
    n = len(strict.view())  # Amma was never analysed
    assert n == 2
    count = 1 + sum(m["chat_jid"] == AMMA for m in strict.rows("messages"))
    maybe = answer(claim("commitment", f"m{count - 1}", "bring the cake"))
    result, asked = strict.analyse(maybe, {"verdicts": [{"item": 0, "supported": "no"}]})
    assert len(asked) == 2 and strict.view()["commitments"] == [] and result == "flagged"


# ------------------------------------------------------------------ privacy and limits


def test_groups_banks_ads_and_codes_never_reach_the_ai(ready):  # noqa: F811
    with Store(ready.store_path) as store:
        may = {c["jid"] for c in insights.open_conversations(ready, store)}
        for jid in (GROUP_ACTIVE, BANK, SHOP, COURIER):
            assert jid not in may
            with pytest.raises(ValueError, match="no conversation"):
                insights.find(ready, store, insights.chat_id(jid))
    assert STRANGER in may


def test_the_ai_sees_masked_text_and_no_ids(ravi):
    say(ravi.cfg, "SECRETID", "Call 98765 43210, the password is hunter22")
    say(ravi.cfg, "B", "Your OTP is 771133", minute=1)
    _, (asked,) = ravi.analyse(answer())
    text = json.dumps(asked)
    for private in ("43210", "hunter22", "771133", "919800000006", "SECRETID", "@lid"):
        assert private not in text


def test_logs_hold_no_names_and_no_text(ravi, caplog):
    caplog.set_level("DEBUG")
    say(ravi.cfg, "A", "Can you bring the drill?")
    ravi.analyse(answer(claim("request", "m2", "bring the drill", description="Bring the drill")))
    ravi.analyse("nonsense about the drill", again=True)
    assert caplog.text and "drill" not in caplog.text.lower() and "ravi" not in caplog.text.lower()


def test_messages_are_never_changed(ravi):
    say(ravi.cfg, "A", "Can you bring the drill?")
    with Store(ravi.cfg.store_path) as store:
        pending.refresh(ravi.cfg, store)
    before = ravi.rows("messages")
    ravi.analyse(answer(claim("request", "m2", "bring the drill")))
    with Store(ravi.cfg.store_path) as store:
        assert insights.forget(store, None) == 1
    assert ravi.rows("messages") == before
    assert ravi.rows("insight_items") == ravi.rows("insight_sources") == []


def test_daily_limit(ravi, monkeypatch):
    monkeypatch.setenv("WHATSAPP_AGENT_DAILY_LIMIT", "1")
    phone = Phone(load_config(ravi.cfg.source_path))
    say(phone.cfg, "A", "Hello there")
    phone.analyse(answer())
    say(phone.cfg, "B", "And again", minute=5)
    with pytest.raises(insights.LimitReached):
        phone.analyse(answer())


def test_nothing_here_can_send_delete_or_act():
    for module in (insights, insight_check, insight_dates, insight_models, insight_provider):
        source, names = inspect.getsource(module), set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                names |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                names |= {str(node.module), *(a.name for a in node.names)}
        assert not names & {"delete_chats", "send_message", "alerts", "subprocess", "socket"}
        assert not names & {"urllib.request", "http.client", "requests", "webbrowser"}
        assert not {"open_draft", "bridge_api_url", "startfile"} & set(
            source.replace("(", " ").split()
        )


# ------------------------------------------------------------------ lists and commands


def test_the_lists(ravi):
    say(ravi.cfg, "A", "Can you bring the drill by tomorrow?")
    say(ravi.cfg, "B", "I'll bring the ladder", minute=1)
    ravi.analyse(
        answer(
            claim("request", "m2", "bring the drill", description="Bring the drill",
                  due=due("by tomorrow", "m2")),
            claim("commitment", "m3", "bring the ladder", description="Bring the ladder", owner="contact"),
        )
    )  # fmt: skip
    names = {k: [i["description"] for i in ravi.open(k)] for k in insights.Kind.__args__}
    assert names == {
        "all": ["Bring the drill", "Bring the ladder"],
        "responses": ["Bring the drill"],
        "requests": ["Bring the drill"],
        "commitments": ["Bring the ladder"],
        "deadlines": ["Bring the drill"],
    }
    assert ravi.view()["reply_status"] == "reply_required"
    assert not ravi.open("deadlines")[0]["overdue"]
    assert ravi.open("deadlines", now=NOW + timedelta(days=2))[0]["overdue"]


def test_what_the_owner_settled_stays_settled(ravi):
    say(ravi.cfg, "A", "Can you bring the drill?")
    task = answer(claim("request", "m2", "bring the drill"))
    ravi.analyse(task)
    ((item),) = ravi.open()
    with Store(ravi.cfg.store_path) as store:
        insights.settle(store, item["id"], "done", NOW)
        with pytest.raises(ValueError, match="no item"):
            insights.settle(store, "nope", "done", NOW)
    ravi.analyse(task, again=True)
    assert ravi.open() == []


def test_commands(ravi, capsys, monkeypatch):
    say(ravi.cfg, "A", "Can you bring the drill?")
    monkeypatch.setenv("WHATSAPP_AGENT_PROVIDER", "mock")

    def run(*args):
        code = cli.main(["--config", str(ravi.cfg.source_path), "insights", *args])
        return code, capsys.readouterr().out

    assert "2 new, 2 read" in run("analyse", "--days", "9999", "--dry-run")[1]
    assert ravi.rows("insight_runs") == []
    code, out = run("analyse", "--chat", ravi.one)
    assert code == 0 and "Ravi Kumar: flagged" in out  # the question was found by a fixed rule
    assert "found_by_rule" in run("open")[1]
    assert json.loads(run("show", ravi.one)[1])["analysis_metadata"]["model"] == "mock"
    assert "conversations analysed: 1" in run("status")[1]
    assert "Forgotten: 1" in run("forget", "--all")[1]
    with pytest.raises(SystemExit, match="--again needs --chat"):
        run("analyse", "--again")


def test_settings(cfg, monkeypatch):
    assert cfg.insights.timezone == "Asia/Kolkata" and cfg.insights.verify is False
    monkeypatch.setenv("WHATSAPP_AGENT_PROVIDER", "pigeon")
    with pytest.raises(ValueError, match="unknown AI provider"):
        insight_provider.get_provider(load_config(cfg.source_path))
