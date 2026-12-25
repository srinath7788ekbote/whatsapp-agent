"""The ad watcher's trial: it judges and logs, protects first, and has no way to delete."""

from __future__ import annotations

import ast
import inspect
import sqlite3
from datetime import UTC, datetime

import pytest
from conftest import AMMA, BANK, COURIER, FRIEND, PROMO_TEXT, SHOP, STRANGER

from whatsapp_agent import cleanup, cli, watch
from whatsapp_agent.store import Store

NOW = datetime(2026, 11, 2, tzinfo=UTC)
SHOP_ID = cleanup.chat_id(SHOP)


@pytest.fixture
def ready(cfg, capsys):
    conn = sqlite3.connect(cfg.bridge_whatsmeow_db)
    conn.execute("CREATE TABLE whatsmeow_chat_settings (chat_jid TEXT, archived INTEGER)")
    conn.commit()
    conn.close()
    assert cli.main(["--config", str(cfg.source_path), "run"]) == 0
    capsys.readouterr()
    state = watch.start_trial(cfg, NOW)
    state["since"] = 0  # the synthetic messages are older than the trial
    cleanup.write_json(watch.state_path(cfg), state)
    return cfg


class FakeClaude:
    def __init__(self, kind="ad"):
        self.kind, self.seen = kind, []

    def __call__(self, data):
        self.seen.append(data)
        return watch.Judgement(self.kind, "synthetic reason", 10)


def add_message(cfg, jid, text, at="2026-11-01 20:00:00+05:30", from_me=0, key="NEW1"):
    conn = sqlite3.connect(cfg.bridge_messages_db)
    conn.execute(
        "INSERT INTO messages (id, chat_jid, sender, content, timestamp, is_from_me) VALUES (?,?,?,?,?,?)",
        (key, jid, jid.split("@")[0], text, at, from_me),
    )
    conn.commit()
    conn.close()
    for command in ("sync", "classify"):  # as the watcher does
        assert cli.main(["--config", str(cfg.source_path), command]) == 0


def run(cfg, judge, now=NOW):
    with Store(cfg.store_path) as store:
        lines = watch.run_once(cfg, store, watch.load_state(cfg), now, judge)
    return {line["id"]: line for line in lines}


def test_business_ad_would_go_and_nobody_else(ready):
    claude = FakeClaude()
    lines = run(ready, claude)
    assert [i for i, line in lines.items() if line["action"] == "would delete"] == [SHOP_ID]
    asked = {cleanup.chat_id(j) for j in (STRANGER, PROMO_TEXT)}
    assert {i for i, line in lines.items() if line["action"] == "ask"} >= asked  # not a business
    assert not lines.keys() & {cleanup.chat_id(j) for j in (AMMA, FRIEND)}  # saved contacts
    # A bank and a one-time code are kept without showing them to Claude.
    assert all(lines[cleanup.chat_id(j)]["by"] == "fixed rule" for j in (BANK, COURIER))
    assert "HDFC Bank" not in {d["sender"] for d in claude.seen}
    assert "4821" not in str(claude.seen)


@pytest.mark.parametrize("kind", ["bank", "order", "useful", "unsure"])
def test_only_ad_can_ever_mean_delete(ready, kind):
    assert "would delete" not in {line["action"] for line in run(ready, FakeClaude(kind)).values()}


@pytest.mark.parametrize(
    "text",
    [
        "Your order 1234 is out for delivery",
        "Invoice attached. Flat 50% off next time!",
        "Your booking is confirmed",
        "OTP is 991122",
        "Your complaint no 88 is closed",
        "Rs 500 debited from a/c XX12",
    ],
)
def test_one_real_order_or_bill_protects_the_whole_chat(ready, text):
    add_message(ready, SHOP, text, at="2026-11-01 08:00:00+05:30")  # older than the ads
    line = run(ready, FakeClaude())[SHOP_ID]
    assert (line["action"], line["by"]) == ("keep", "fixed rule")


def test_credited_as_bait_is_left_to_claude(ready):
    add_message(ready, SHOP, "100 has been credited to your account.\nReply STOP to opt out")
    line = run(ready, FakeClaude())[SHOP_ID]
    assert (line["action"], line["by"]) == ("would delete", "Claude")


CART = "You have 3 items in your cart! *Complete Your Order* See today's offers"
POINTS = "*Diamonds Credited*: You have earned *89* Diamonds for your order *12345* on Sunday"


def test_a_cart_reminder_is_not_an_order(ready):
    add_message(ready, SHOP, CART)
    line = run(ready, FakeClaude())[SHOP_ID]
    assert (line["action"], line["by"]) == ("would delete", "Claude")


@pytest.mark.parametrize(
    "text",
    [
        "Complete your order. Your order 1234 is out for delivery",
        "Payment failed. Complete your order",
        "Please confirm your order",
    ],
)
def test_a_real_order_next_to_cart_words_still_protects(ready, text):
    add_message(ready, SHOP, text)
    assert run(ready, FakeClaude())[SHOP_ID]["by"] == "fixed rule"


def test_points_for_an_order_protect_until_the_owner_says_ads_can_go(ready):
    add_message(ready, SHOP, POINTS)
    assert run(ready, FakeClaude())[SHOP_ID]["by"] == "fixed rule"
    with Store(ready.store_path) as store:
        watch.answer(ready, store, SHOP_ID, "ads can go")
    assert run(ready, FakeClaude())[SHOP_ID]["action"] == "would delete"
    add_message(
        ready, SHOP, "Your order 12345 has shipped", at="2026-11-01 21:00:00+05:30", key="N2"
    )
    assert run(ready, FakeClaude())[SHOP_ID]["by"] == "fixed rule"


def test_claude_sees_a_long_chat_as_a_whole_or_it_is_not_deleted(ready):
    for i in range(45):
        add_message(ready, SHOP, f"Sale number {i}", key=f"L{i}")
    claude = FakeClaude()
    assert run(ready, claude)[SHOP_ID]["action"] == "would delete"
    shown = next(d for d in claude.seen if d["sender"] == "ShopKart")["messages"]
    assert sum(m.startswith("Sale number") for m in shown) == 45
    for i in range(45, 65):
        add_message(ready, SHOP, f"Sale number {i}", at="2026-11-01 21:00:00+05:30", key=f"L{i}")
    assert run(ready, claude)[SHOP_ID]["action"] == "ask"


def test_text_that_cannot_be_read_is_never_deleted(ready):
    add_message(ready, SHOP, watch.UNREADABLE)
    assert run(ready, FakeClaude())[SHOP_ID]["action"] == "ask"


def test_a_reply_by_the_owner_protects_the_chat(ready):
    add_message(ready, SHOP, "please send it", at="2026-11-01 08:00:00+05:30", from_me=1)
    assert run(ready, FakeClaude())[SHOP_ID]["reason"] == "you wrote in this chat"


def test_a_stop_reply_does_not_protect_an_ad(ready):
    add_message(ready, SHOP, " Stop. ", from_me=1)
    claude = FakeClaude()
    assert run(ready, claude)[SHOP_ID]["action"] == "would delete"
    shown = next(d for d in claude.seen if d["sender"] == "ShopKart")
    assert "Stop." not in shown["messages"]


def test_each_message_is_judged_once_and_after_a_pause(ready):
    claude = FakeClaude()
    run(ready, claude)
    asked = len(claude.seen)
    assert run(ready, claude) == {} and len(claude.seen) == asked
    add_message(ready, SHOP, "Sale ends today")  # 14:30 UTC
    assert run(ready, claude, datetime(2026, 11, 1, 14, 31, tzinfo=UTC)) == {}
    assert run(ready, claude, datetime(2026, 11, 1, 14, 32, tzinfo=UTC)).keys() == {SHOP_ID}


def test_no_answer_from_claude_keeps_the_chat_waiting(ready):
    def offline(data):
        raise watch.JudgeUnavailable("offline")

    with pytest.raises(watch.JudgeUnavailable):
        run(ready, offline)
    assert "judged_ts" not in watch.load_state(ready)["chats"].get(SHOP_ID, {})
    assert run(ready, FakeClaude())[SHOP_ID]["action"] == "would delete"


def test_daily_limit(ready, monkeypatch):
    monkeypatch.setattr(watch, "MAX_CALLS_PER_DAY", 1)
    claude = FakeClaude()
    with pytest.raises(watch.JudgeUnavailable, match="limit"):
        run(ready, claude)
    assert len(claude.seen) == 1


def test_a_rule_is_suggested_after_three_ads_and_saved_only_by_the_owner(ready):
    claude = FakeClaude()
    for i in range(3):
        add_message(ready, SHOP, f"Sale number {i}", at=f"2026-11-01 2{i}:00:00+05:30", key=f"N{i}")
        run(ready, claude)
    assert watch.suggestions(watch.load_state(ready)) == [SHOP_ID]
    assert "always delete?" in watch.report(ready)
    assert cleanup.load_rules(ready) == []
    with Store(ready.store_path) as store:
        watch.answer(ready, store, SHOP_ID, "ads can go")
    assert cleanup.load_rules(ready) == ["Ads from ShopKart can always be deleted."]
    assert watch.suggestions(watch.load_state(ready)) == []
    # A clear ad from that sender now needs no question; anything else still does.
    asked = len(claude.seen)
    add_message(ready, SHOP, "Flat 50% off", at="2026-11-01 23:10:00+05:30", key="N8")
    assert run(ready, claude)[SHOP_ID]["by"] == "your rule" and len(claude.seen) == asked
    add_message(ready, SHOP, "Please call us back", at="2026-11-01 23:20:00+05:30", key="N9")
    assert run(ready, FakeClaude("useful"))[SHOP_ID]["action"] == "keep"


def test_keep_answer_holds_against_claude(ready):
    run(ready, FakeClaude())
    with Store(ready.store_path) as store:
        watch.answer(ready, store, SHOP_ID, "keep")
        with pytest.raises(ValueError, match="nothing saved"):
            watch.answer(ready, store, "nope", "keep")
    assert cleanup.load_notes(ready)[SHOP_ID]["by_user"] is True
    add_message(ready, SHOP, "Mega sale")
    assert run(ready, FakeClaude())[SHOP_ID]["reason"] == "you decided to keep it"


def test_the_owners_yes_lifts_only_the_name_protection(ready):
    bajaj = "919800000099@s.whatsapp.net"
    one = cleanup.chat_id(bajaj)
    for db, sql, row in (
        (ready.bridge_messages_db, "INSERT INTO chats (jid, name) VALUES (?, ?)", (bajaj, "Bajaj")),
        (
            ready.bridge_whatsmeow_db,
            "INSERT INTO whatsmeow_contacts VALUES (?, ?, NULL, NULL, NULL, ?)",
            ("me", bajaj, "Bajaj offers"),
        ),
    ):
        conn = sqlite3.connect(db)
        conn.execute(sql, row)
        conn.commit()
        conn.close()
    add_message(ready, bajaj, "Get an instant loan offer")
    assert run(ready, FakeClaude())[one]["reason"] == "protected name or number"
    with Store(ready.store_path) as store:
        watch.answer(ready, store, one, "ads can go")
    # The answer counts at once, and Claude reads the chat, because it never has before.
    line = run(ready, FakeClaude())[one]
    assert (line["action"], line["by"]) == ("would delete", "Claude")
    add_message(ready, bajaj, "Your EMI due on 5th", at="2026-11-01 21:00:00+05:30", key="NEW2")
    add_message(ready, bajaj, "Rs 900 debited", at="2026-11-01 21:01:00+05:30", key="NEW3")
    assert run(ready, FakeClaude())[one]["by"] == "fixed rule"


def test_an_answer_given_while_judging_is_not_lost(ready):
    def slow_claude(data):
        state = watch.load_state(ready)
        state["chats"].setdefault(SHOP_ID, {"name": "ShopKart", "log": []})["approved"] = False
        cleanup.write_json(watch.state_path(ready), state)
        return watch.Judgement("ad", "synthetic reason")

    run(ready, slow_claude)
    assert watch.load_state(ready)["chats"][SHOP_ID]["approved"] is False


def test_the_trial_lasts_a_week_and_is_not_restarted(cfg):
    state = watch.start_trial(cfg, NOW)
    assert state["ends"].startswith("2026-11-09")
    assert watch.start_trial(cfg, datetime(2026, 11, 5, tzinfo=UTC)) == state


def test_the_watcher_has_no_way_to_delete_or_send():
    tree = ast.parse(inspect.getsource(watch))
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names |= {str(node.module), *(a.name for a in node.names)}
    banned = {"delete_chats", "run_delete", "post_delete", "urllib", "urllib.request", "socket"}
    assert not names & banned
    assert "bridge_api_url" not in inspect.getsource(watch)


def test_claude_runs_without_tools_or_settings(monkeypatch):
    seen = {}

    def fake_run(command, **kwargs):
        seen["command"], seen["input"] = command, kwargs["input"]
        reply = '{"structured_output": {"kind": "ad", "reason": "x"}, "usage": {"input_tokens": 5}}'
        return watch.subprocess.CompletedProcess(command, 0, reply, "")

    monkeypatch.setattr(watch.shutil, "which", lambda name: name)
    monkeypatch.setattr(watch.subprocess, "run", fake_run)
    assert watch.ask_claude({"messages": ["private text"]}) == watch.Judgement("ad", "x", 5)
    assert seen["command"][seen["command"].index("--tools") + 1] == ""
    assert {"--safe-mode", "--strict-mcp-config", "--no-session-persistence"} <= set(
        seen["command"]
    )
    assert "private text" in seen["input"] and "private text" not in " ".join(
        seen["command"]
    )  # chat text goes through stdin only


@pytest.mark.parametrize("out", ["", "not json", '{"is_error": true}', "[]"])
def test_a_broken_answer_is_never_a_verdict(monkeypatch, out):
    monkeypatch.setattr(watch.shutil, "which", lambda name: name)
    monkeypatch.setattr(
        watch.subprocess, "run", lambda c, **k: watch.subprocess.CompletedProcess(c, 1, out, "")
    )
    with pytest.raises(watch.JudgeUnavailable):
        watch.ask_claude({})
