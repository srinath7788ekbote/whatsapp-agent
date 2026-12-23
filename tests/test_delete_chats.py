"""Batch deletion: pacing, skipping, and stopping at the first problem."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from whatsapp_agent import delete_chats as d


def _targets(n: int) -> list[d.Target]:
    return [d.Target(f"id{i}", f"9198000000{i:02}@s.whatsapp.net", f"M{i}", "x") for i in range(n)]


def test_five_then_a_minute() -> None:
    waits: list[float] = []
    seen: list[str] = []
    result = d.run_batches(
        _targets(12), lambda t: True, lambda t, ok: seen.append(t.chat_id), waits.append
    )
    assert result == (12, 0) and len(seen) == 12
    assert [i for i, w in enumerate(waits, 1) if w == d.BATCH_PAUSE] == [5, 10]
    assert all(d.CHAT_GAP[0] <= w <= d.CHAT_GAP[1] for w in waits if w != d.BATCH_PAUSE)


def test_stops_at_first_failure_and_keeps_progress() -> None:
    seen: list[str] = []

    def delete(t: d.Target) -> bool:
        if t.chat_id == "id2":
            raise d.DeleteFailed("no")
        return True

    with pytest.raises(d.DeleteFailed):
        d.run_batches(_targets(5), delete, lambda t, ok: seen.append(t.chat_id), lambda s: None)
    assert seen == ["id0", "id1"]


@pytest.fixture
def bridge() -> Iterator[tuple[str, dict]]:
    state: dict = {"status": 200, "body": {"success": True}, "got": []}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            state["got"].append((self.path, self.headers["Authorization"], json.loads(raw)))
            self.send_response(state["status"])
            self.end_headers()
            self.wfile.write(json.dumps(state["body"]).encode())

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/api", state
    server.shutdown()
    server.server_close()


def test_post_delete(bridge: tuple[str, dict]) -> None:
    url, state = bridge
    target = _targets(1)[0]
    assert d.post_delete(url, "tok", target) is True
    assert state["got"] == [
        (
            "/api/delete-chat",
            "Bearer tok",
            {"chat_jid": target.jid, "last_message_id": "M0"},
        )
    ]


@pytest.mark.parametrize(
    ("status", "message", "skips"),
    [
        (409, "the chat changed since it was approved", True),
        (403, "saved contacts are never deleted", True),
        (403, "read-only bridge: route disabled", False),
        (429, "too many deletions; wait a minute", False),
        (502, "WhatsApp refused the change", False),
    ],
)
def test_refusals(bridge: tuple[str, dict], status: int, message: str, skips: bool) -> None:
    url, state = bridge
    state.update(status=status, body={"success": False, "message": message})
    if skips:
        assert d.post_delete(url, "tok", _targets(1)[0]) is False
    else:
        with pytest.raises(d.DeleteFailed):
            d.post_delete(url, "tok", _targets(1)[0])
