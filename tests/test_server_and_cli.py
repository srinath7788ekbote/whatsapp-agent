import asyncio
import http.server
import threading

import pytest

from whatsapp_agent import cli, server
from whatsapp_agent.config import load_config

EXPECTED_TOOLS = {
    "overview",
    "list_chats",
    "get_delete_candidates",
    "get_review_sample",
    "record_review_verdict",
    "get_style_profile",
    "get_festival_examples",
    "get_cleanup_guide",
    "read_cleanup_chats",
    "save_cleanup_notes",
    "get_cleanup_questions",
    "add_personal_rule",
    "get_pending_chats",
    "settle_pending_chat",
    "open_draft",
    "get_conversation_insights",
    "list_open_items",
    "get_writing_profile",
    "check_draft",
}


def test_mcp_exposes_only_read_tools():
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert names == EXPECTED_TOOLS
    forbidden = ("send", "react", "mark", "archive", "typing", "reply", "forward", "remove")
    assert not [n for n in names if any(f in n for f in forbidden)]


def test_cli_run_end_to_end(cfg, capsys):
    assert cli.main(["--config", str(cfg.source_path), "run"]) == 0
    out = capsys.readouterr().out
    assert '"delete": 2' in out
    assert "Exported" in out
    assert cli.main(["--config", str(cfg.source_path), "show", "delete"]) == 0
    assert "ShopKart" in capsys.readouterr().out


def test_doctor_passes_without_running_bridge(cfg, capsys):
    assert cli.main(["--config", str(cfg.source_path), "doctor"]) == 0
    out = capsys.readouterr().out
    assert "[OK  ] messages.db read-only" in out
    assert "[SKIP] bridge write routes" in out


class _Bridge(http.server.BaseHTTPRequestHandler):
    status, body = 403, b'{"success":false,"message":"read-only bridge: route disabled"}'

    def do_GET(self):  # noqa: N802
        self.send_response(self.status)
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *args):
        pass


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (403, b'{"message":"read-only bridge: route disabled"}', "ok"),
        (405, b"Method not allowed", "fail"),  # what an unpatched bridge answers
    ],
)
def test_probe_detects_hardened_bridge(tmp_path, cfg, status, body, expected):
    handler = type("H", (_Bridge,), {"status": status, "body": body})
    srv = http.server.HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        (cfg.bridge_whatsmeow_db.parent / ".bridge-token").write_text("t0ken")
        path = cfg.source_path
        path.write_text(
            path.read_text().replace(
                "http://127.0.0.1:9/api", f"http://127.0.0.1:{srv.server_port}/api"
            )
        )
        result, _ = cli.probe_write_route(load_config(path))
        assert result == expected
    finally:
        srv.shutdown()
