"""One message, one saved contact, one yes."""

from __future__ import annotations

import ast
import inspect
import json
from datetime import datetime, timedelta

import pytest
from conftest import AMMA, GROUP_ACTIVE, SHOP
from test_pending import ready  # noqa: F401 - the same synthetic phone

from whatsapp_agent import cleanup, send_message
from whatsapp_agent.cleanup import chat_id
from whatsapp_agent.store import Store

NOW = datetime.fromisoformat("2026-11-02 12:00:00+05:30")


def approve(cfg, jid, text, now=NOW):
    with Store(cfg.store_path) as store:
        send_message.approve(cfg, store, chat_id(jid), text, now)
    return json.loads(send_message.approval_path(cfg).read_text(encoding="utf-8"))


def test_the_approval_has_the_person_the_exact_text_and_the_time(ready):  # noqa: F811
    assert approve(ready, AMMA, 'Say "hi" ❤️\nBye') == {
        "to": AMMA,
        "text": 'Say "hi" ❤️\nBye',
        "approved_at": int(NOW.timestamp()),
    }
    assert "Bye" not in send_message.log_path(ready).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "jid, text",
    [(SHOP, "hi"), (GROUP_ACTIVE, "hi"), (AMMA, ""), (AMMA, "x" * 1001), (AMMA, "Call [number]")],
)
def test_what_may_not_be_sent(ready, jid, text):  # noqa: F811
    with pytest.raises(ValueError):
        approve(ready, jid, text)
    assert not send_message.approval_path(ready).exists()


def test_not_the_same_text_twice_by_accident(ready):  # noqa: F811
    approve(ready, AMMA, "hi")
    with pytest.raises(ValueError, match="just sent"):
        approve(ready, AMMA, "hi", NOW + timedelta(minutes=5))
    approve(ready, AMMA, "hi", NOW + timedelta(minutes=11))


def test_ten_a_day(ready):  # noqa: F811
    for i in range(10):
        approve(ready, AMMA, f"hi {i}")
    with pytest.raises(ValueError, match="limit"):
        approve(ready, AMMA, "one more")
    approve(ready, AMMA, "tomorrow", NOW + timedelta(days=1))


def test_without_yes_it_only_shows_the_message(ready, capsys, monkeypatch):  # noqa: F811
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("\ufeffhi there\n"))
    assert cleanup.main(["send", "--chat", chat_id(AMMA)], ready) == 0
    out = capsys.readouterr().out
    assert "To: Amma\nText: hi there\n" in out and "Nothing is approved" in out
    assert not send_message.approval_path(ready).exists()


def test_it_cannot_reach_the_bridge_itself():
    names = set()
    for node in ast.walk(ast.parse(inspect.getsource(send_message))):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names |= {str(node.module), *(a.name for a in node.names)}
    assert not names & {"subprocess", "urllib.request", "http.client", "socket", "delete_chats"}
