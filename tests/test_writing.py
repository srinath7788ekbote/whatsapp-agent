"""Drafts in the owner's style: learned from their own messages only, checked, and never sent.

All people and messages here are invented.
"""

from __future__ import annotations

import ast
import asyncio
import inspect
import json
import sqlite3
from datetime import datetime, timedelta

import pytest
from conftest import AMMA, BANK, RAVI_LID, STRANGER
from test_pending import add, ready  # noqa: F401 - the same synthetic phone

from whatsapp_agent import alerts, cli, insights, pending, server, writing
from whatsapp_agent.config import load_config
from whatsapp_agent.insight_provider import Mock
from whatsapp_agent.store import Store

NOW = datetime.fromisoformat("2026-11-02 12:00:00+05:30")
MINE = [
    "haan bhai..",
    "ok bro",
    "aa raha hu..",
    "kal milte hai",
    "done bhai",
    "accha theek hai",
    "call karta hu..",
    "nahi yaar",
]


def fill(cfg, jid, texts, who=1, start="2026-10-20 10:00:00+05:30"):
    at = datetime.fromisoformat(start)
    for n, text in enumerate(texts):
        when = (at + timedelta(minutes=5 * n)).isoformat(sep=" ")
        add(cfg, jid, text, at=when, from_me=who, key=f"{jid[:4]}{who}{n}{start[:10]}")


@pytest.fixture
def cfg_(ready):  # noqa: F811
    fill(ready, RAVI_LID, MINE)
    add(ready, RAVI_LID, "Bhai can you bring the drill?", key="ASK", at="2026-11-02 11:00:00+05:30")
    with Store(ready.store_path) as store:
        pending.refresh(ready, store)
    return ready


def voice_of(cfg, jid):
    with Store(cfg.store_path) as store:
        chat = insights.find(cfg, store, insights.chat_id(jid))
        return writing.voice(cfg, store, chat), chat


def check(cfg, jid, text, **more):
    return writing.check_text(text, *voice_of(cfg, jid), **more)


def codes(result):
    return [p["code"] for p in result["problems"]]


# ------------------------------------------------------------------ profile


def test_the_profile_of_a_person_uses_only_my_messages_to_them(cfg_):
    fill(cfg_, RAVI_LID, ["Kindly revert at the earliest, regards"] * 6, who=0)
    with Store(cfg_.store_path) as store:
        pending.refresh(cfg_, store)
        found = writing.profile(cfg_, store, insights.chat_id(RAVI_LID))
    assert found["observed"]["from"] == "this person"
    assert found["observed"]["own_messages"] == len(voice_of(cfg_, RAVI_LID)[0].texts)
    assert "haan bhai.." in found["observed"]["samples"]
    assert "Kindly" not in json.dumps(found)


def test_an_unknown_person_gets_a_neutral_profile(cfg_):
    who, _ = voice_of(cfg_, STRANGER)
    assert (who.relationship, who.basis, who.texts) == ("unknown", "neutral", [])
    with Store(cfg_.store_path) as store:
        found = writing.describe(cfg_, store, who)
    assert found["observed"]["samples"] == [] and any("neutral" in a for a in found["assumed"])


def test_a_new_friend_gets_the_profile_of_friends(cfg_):
    with Store(cfg_.store_path) as store:
        for jid in (RAVI_LID, STRANGER):
            writing.save_person(store, insights.chat_id(jid), relationship="friends")
            chat = insights.find(cfg_, store, insights.chat_id(jid))
            writing.save_person(store, insights.conversation_id(chat), relationship="friends")
    fill(cfg_, RAVI_LID, ["haan", "ok"], start="2026-10-25 10:00:00+05:30")
    with Store(cfg_.store_path) as store:
        pending.refresh(cfg_, store)
    who, _ = voice_of(cfg_, STRANGER)
    assert (who.relationship_from, who.basis) == ("owner", "this group of people")
    assert who.known < voice_of(cfg_, RAVI_LID)[0].known


def test_samples_leave_out_private_messages(cfg_):
    private = ["my number is 98765 43210", "otp is 1234", "mail me at a@b.co", "see https://x.co/1"]
    assert writing.samples(["ok bro", *private, "ok bro"]) == ["ok bro"]


def test_a_protected_chat_has_no_profile(cfg_):
    with Store(cfg_.store_path) as store, pytest.raises(ValueError, match="no conversation"):
        writing.profile(cfg_, store, insights.chat_id(BANK))


# ------------------------------------------------------------------ skill and preferences


def with_skill(cfg, monkeypatch, pattern):
    monkeypatch.setenv("WHATSAPP_AGENT_STYLE_SKILL", str(pattern))
    return load_config(cfg.source_path)


def test_only_the_whatsapp_part_of_the_skill_is_used(cfg_, tmp_path, monkeypatch):
    folder = tmp_path / "plugin_1"
    folder.mkdir()
    text = "# Me\n## Email\nLong letters.\n## WhatsApp\nShort. Two dots.\n### Friends\nbro\n## Speech\nJokes.\n"
    (folder / "SKILL.md").write_text(text, encoding="utf-8")
    cfg = with_skill(cfg_, monkeypatch, tmp_path / "plugin_*" / "SKILL.md")
    assert writing.load_skill(cfg) == ("## WhatsApp\nShort. Two dots.\n### Friends\nbro", "")


def test_a_missing_skill_is_said_and_not_hidden(cfg_, tmp_path, monkeypatch):
    assert writing.load_skill(cfg_) == ("", "no writing skill is set in the config")
    cfg = with_skill(cfg_, monkeypatch, tmp_path / "nothing.md")
    with Store(cfg.store_path) as store:
        found = writing.profile(cfg, store, insights.chat_id(RAVI_LID))
    assert found["skill"] is None and found["skill_missing"] == "the writing skill was not found"
    (tmp_path / "nothing.md").write_text("## Email\nx", encoding="utf-8")
    assert "no part called WhatsApp" in writing.load_skill(cfg)[1]


def test_what_i_say_is_kept_apart_from_what_was_seen(cfg_):
    writing.add_preference(cfg_, "Never use  'dear'")
    writing.add_preference(cfg_, "Never use 'dear'")
    with Store(cfg_.store_path) as store:
        chat = insights.find(cfg_, store, insights.chat_id(RAVI_LID))
        writing.save_person(store, insights.conversation_id(chat), stated=["Call him Ravi"])
        found = writing.profile(cfg_, store, insights.chat_id(RAVI_LID))
    assert found["stated_by_owner"] == ["Never use 'dear'", "Call him Ravi"]
    assert found["learned_from_edits"] == []


# ------------------------------------------------------------------ check of a draft


def test_a_reply_in_my_style_passes(cfg_):
    found = check(cfg_, RAVI_LID, "nahi yaar..", answers=["ASK"])
    assert found["problems"] == [] and not found["look_closely"]


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Kindly note that I shall revert", "too_formal"),
        ("ok bro " * 12, "too_long"),
        ("ok bro.", "punctuation"),
        ("ok bro 🙏", "emoji"),
        ("ನಾಳೆ ಬರ್ತೀನಿ", "other_language"),
        ("Procrastination notwithstanding, equipment forthcoming", "unusual_words"),
        ("ok bro at 7", "new_number"),
        ("ok bro on Sunday", "new_day"),
        ("call [number] bro", "masked_text"),
        ("I'll bring it", "promise"),
        ("haan bhai", "agrees"),
    ],
)
def test_what_is_wrong_with_a_draft(cfg_, text, code, monkeypatch):
    monkeypatch.setattr(writing, "MIN_WORDS", 1)
    assert code in codes(check(cfg_, RAVI_LID, text))


def test_facts_from_the_conversation_are_fine(cfg_):
    add(cfg_, RAVI_LID, "Sunday 7 baje?", key="ASK2", at="2026-11-02 11:05:00+05:30")
    with Store(cfg_.store_path) as store:
        pending.refresh(cfg_, store)
    assert not {"new_number", "new_day"} & set(codes(check(cfg_, RAVI_LID, "Sunday 7 ok bro")))


@pytest.mark.parametrize(
    "text", ["I'll check and tell you", "dekh ke batata hu bhai..", "nahi yaar.. nahi aa paunga"]
)
def test_let_me_check_and_no_are_not_promises(cfg_, text):
    assert "promise" not in codes(check(cfg_, RAVI_LID, text))


def test_a_promise_next_to_let_me_check_is_still_seen(cfg_):
    text = "I'll check the drill. I will bring the ladder"
    assert "promise" in codes(check(cfg_, RAVI_LID, text))


def test_what_only_i_can_know_is_marked(cfg_):
    known = check(cfg_, RAVI_LID, "Hey sorry. Yes, it is here. I'll check", only_owner_knows=True)
    assert {"agrees", "only_you_know"} <= set(codes(known))
    assert "only_you_know" in codes(check(cfg_, RAVI_LID, "It is broken", only_owner_knows=True))
    assert codes(check(cfg_, RAVI_LID, "let me check", only_owner_knows=True)) == []


def test_slang_to_somebody_senior_is_noticed(cfg_):
    with Store(cfg_.store_path) as store:
        chat = insights.find(cfg_, store, insights.chat_id(STRANGER))
        writing.save_person(store, insights.conversation_id(chat), relationship="leadership")
    found = check(cfg_, STRANGER, "yo dude")
    assert "too_casual" in codes(found) and found["look_closely"]


def test_a_draft_must_answer_a_message_of_the_other_person(cfg_):
    assert "answers_nothing" in codes(check(cfg_, RAVI_LID, "nahi yaar", answers=[]))


# ------------------------------------------------------------------ suggestions


def reply(text, answers=("m1",), label="Reply"):
    return {"label": label, "text": text, "answers": list(answers)}


def test_suggestions_use_the_chat_and_the_profile_and_come_checked(cfg_):
    with Store(cfg_.store_path) as store:
        chat = insights.find(cfg_, store, insights.chat_id(RAVI_LID))
        last = f"m{len(chat['msgs'][-writing.RECENT :])}"
        mock = Mock(
            {
                "replies": [reply("Yes, I'll bring it at 9", [last]), reply("nahi yaar..", [last])],
                "question_for_owner": "Do you have the drill?",
            }
        )
        found = writing.suggest(cfg_, store, insights.chat_id(RAVI_LID), mock, NOW)
        kept = store.conn.execute("SELECT draft, final FROM writing_drafts").fetchall()
    replies = {r["text"]: codes(r) for r in found["replies"]}
    assert replies["nahi yaar.."] == ["only_you_know"]
    assert {"promise", "agrees", "new_number"} <= set(replies["Yes, I'll bring it at 9"])
    assert found["question_for_owner"] and found["skill_missing"]
    assert mock.seen[0]["messages"][-1]["text"].endswith("bring the drill?")
    assert mock.seen[0]["writing"]["observed"]["from"] == "this person"
    assert len(kept) == 2 and all(r["final"] is None for r in kept)


def test_a_useless_answer_gives_no_draft(cfg_):
    with Store(cfg_.store_path) as store, pytest.raises(ValueError, match="no usable answer"):
        writing.suggest(cfg_, store, insights.chat_id(RAVI_LID), Mock("nonsense"), NOW)


# ------------------------------------------------------------------ learning from edits


def edit(cfg, n, draft, final, jid=RAVI_LID):
    """One draft, and what I sent ten minutes later."""
    day = datetime.fromisoformat("2026-11-03 10:00:00+05:30") + timedelta(days=n)
    add(
        cfg,
        jid,
        final,
        key=f"SENT{n}",
        from_me=1,
        at=(day + timedelta(minutes=10)).isoformat(sep=" "),
    )
    with Store(cfg.store_path) as store:
        chat = insights.find(cfg, store, insights.chat_id(jid))
        writing.note_draft(store, insights.conversation_id(chat), draft, day)
        pending.refresh(cfg, store)
        writing.settle_drafts(cfg, store, day + timedelta(hours=1))


def learned(cfg):
    with Store(cfg.store_path) as store:
        return {p["key"]: p for p in writing.patterns(store)}


def test_the_draft_and_what_i_sent_are_both_kept(cfg_):
    edit(cfg_, 0, "Sure, I will come tomorrow.", "sure i will come tomorrow")
    with Store(cfg_.store_path) as store:
        (row,) = store.conn.execute("SELECT * FROM writing_drafts").fetchall()
    assert (row["draft"], row["final"], row["outcome"]) == (
        "Sure, I will come tomorrow.",
        "sure i will come tomorrow",
        "edited",
    )


def test_one_edit_teaches_nothing_and_three_do(cfg_):
    drafts = ["Sure, I will come.", "Okay, please send the file.", "No, it is too late now."]
    for n, draft in enumerate(drafts):
        assert not any(p["active"] for p in learned(cfg_).values())
        edit(cfg_, n, draft, draft.lower().rstrip("."))
    active = {k for k, p in learned(cfg_).items() if p["active"]}
    assert active == {"no_period", "lowercase"}
    with Store(cfg_.store_path) as store:
        found = writing.profile(cfg_, store, insights.chat_id(RAVI_LID))
    assert "No full stop at the end." in found["learned_from_edits"]


def test_a_word_i_keep_replacing_is_learned(cfg_):
    for n, rest in enumerate(["come over now", "send that file", "wait near home"]):
        edit(cfg_, n, f"please {rest}", f"plz {rest}")
    assert learned(cfg_)["word:please>plz"]["active"]


def test_drafts_that_i_send_unchanged_count_against_a_habit(cfg_):
    for n in range(3):
        edit(cfg_, n, f"Sure, number {n} is fine.", f"Sure, number {n} is fine")
    for n in range(3, 7):
        edit(cfg_, n, f"Sure, number {n} is fine.", f"Sure, number {n} is fine.")
    habit = learned(cfg_)["no_period"]
    assert (habit["edits"], habit["chances"], habit["active"]) == (3, 7, False)


def test_another_answer_is_not_an_edit(cfg_):
    edit(cfg_, 0, "Yes, I will come.", "busy today, some other time bro")
    with Store(cfg_.store_path) as store:
        (row,) = store.conn.execute("SELECT * FROM writing_drafts").fetchall()
    assert row["outcome"] == "other" and row["final"] is None and learned(cfg_) == {}


def test_i_can_switch_a_habit_off_and_forget_everything(cfg_):
    for n in range(3):
        edit(cfg_, n, f"Sure, number {n} is fine.", f"Sure, number {n} is fine")
    with Store(cfg_.store_path) as store:
        writing.ignore(store, "no_period")
        assert not {p["key"]: p for p in writing.patterns(store)}["no_period"]["active"]
        assert writing.reset(store) == 3 and writing.patterns(store) == []


def test_messages_of_others_never_teach_anything(cfg_):
    day = datetime.fromisoformat("2026-11-03 10:00:00+05:30")
    add(cfg_, RAVI_LID, "sure i will come", key="THEIRS", at="2026-11-03 10:05:00+05:30")
    with Store(cfg_.store_path) as store:
        chat = insights.find(cfg_, store, insights.chat_id(RAVI_LID))
        writing.note_draft(store, insights.conversation_id(chat), "Sure, I will come.", day)
        pending.refresh(cfg_, store)
        writing.settle_drafts(cfg_, store, day + timedelta(hours=1))
        assert store.conn.execute("SELECT outcome FROM writing_drafts").fetchone()[0] is None


# ------------------------------------------------------------------ pop-ups, tools, commands


def test_a_pop_up_never_offers_an_invented_time(cfg_):
    _, chat = voice_of(cfg_, AMMA)
    chat = {**chat, "kind": "direct", "phone": "919800000001"}
    offers = alerts.choices(
        chat, [{"label": "Yes", "text": "Yes, at 11:45"}, {"label": "No", "text": "Not now"}]
    )
    assert [text for _, text, _ in offers] == ["Not now"]


def test_a_pop_up_gets_the_style_for_this_person(cfg_):
    with Store(cfg_.store_path) as store:
        chat = insights.find(cfg_, store, insights.chat_id(RAVI_LID))
        found = alerts.style(cfg_, store, chat)
        assert found["observed"]["from"] == "this person"
        assert alerts.style(cfg_, store, {"kind": "group"}) == {}


def test_the_tools(cfg_, monkeypatch):
    monkeypatch.setenv("WHATSAPP_AGENT_CONFIG", str(cfg_.source_path))
    one = insights.chat_id(RAVI_LID)
    assert server.get_conversation_insights(one)["analysed"] is False
    assert server.list_open_items()["items"] == []
    assert server.get_writing_profile(one)["contact"] == "Ravi Kumar"
    found = server.check_draft(one, "I'll bring it")
    assert (
        "promise" in codes(found)
        and found["waiting_messages"][-1] == "Bhai can you bring the drill?"
    )
    tools = {t.name: t for t in asyncio.run(server.mcp.list_tools())}
    assert not tools["check_draft"].annotations.destructive_hint


def test_commands(cfg_, capsys, monkeypatch):
    monkeypatch.setenv("WHATSAPP_AGENT_PROVIDER", "mock")
    one = insights.chat_id(RAVI_LID)

    def run(*args):
        assert cli.main(["--config", str(cfg_.source_path), "writing", *args]) == 0
        return capsys.readouterr().out

    run("relationship", one, "friends")
    run("prefer", "Never use 'dear'")
    run("prefer", "Call him Ravi", "--chat", one)
    shown = json.loads(run("show", one))
    assert (shown["relationship"], shown["relationship_from"]) == ("friends", "owner")
    assert shown["stated_by_owner"] == ["Never use 'dear'", "Call him Ravi"]
    assert "promises something" in run("check", one, "I'll bring it")
    assert "Nothing was learned" in run("learned")
    assert "Forgotten: 1" in run("reset")


def test_nothing_here_can_send():
    names = set()
    for node in ast.walk(ast.parse(inspect.getsource(writing))):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names |= {str(node.module), *(a.name for a in node.names)}
    assert not names & {
        "delete_chats",
        "send_message",
        "alerts",
        "subprocess",
        "socket",
        "requests",
    }
    assert "open_draft" not in inspect.getsource(writing)


def test_an_old_database_gets_the_new_tables(tmp_path):
    path = tmp_path / "old.db"
    Store(path).close()
    db = sqlite3.connect(path)
    for table in ("insight_sources", "insight_items", "insight_conversations", "writing_drafts"):
        db.execute(f"DROP TABLE {table}")
    db.commit()
    db.close()
    with Store(path) as store:
        assert store.conn.execute("SELECT COUNT(*) FROM insight_items").fetchone()[0] == 0
