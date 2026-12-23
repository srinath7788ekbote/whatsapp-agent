"""Connecting Claude Desktop keeps every other setting."""

from __future__ import annotations

import json

import pytest

from whatsapp_agent import connect

ENTRY = {"command": "uv", "args": ["run", "whatsapp-agent-mcp"]}


def test_other_settings_stay_and_the_old_file_is_kept(tmp_path):
    path = tmp_path / connect.CONFIG_NAME
    old = {"theme": "dark", "mcpServers": {"other": {"command": "x"}}}
    path.write_text(json.dumps(old), encoding="utf-8")
    assert "Restart" in connect.add_to_desktop(tmp_path, ENTRY)
    new = json.loads(path.read_text(encoding="utf-8"))
    assert new.pop("theme") == "dark"
    assert new["mcpServers"] == {"other": {"command": "x"}, "whatsapp-agent": ENTRY}
    [backup] = tmp_path.glob("*.bak")
    assert json.loads(backup.read_text(encoding="utf-8")) == old
    assert "already" in connect.add_to_desktop(tmp_path, ENTRY)
    assert len(list(tmp_path.glob("*.bak"))) == 1


def test_a_missing_file_is_created(tmp_path):
    connect.add_to_desktop(tmp_path, ENTRY)
    assert json.loads((tmp_path / connect.CONFIG_NAME).read_text(encoding="utf-8")) == {
        "mcpServers": {"whatsapp-agent": ENTRY}
    }


@pytest.mark.parametrize("text", ["{broken", "[]", '{"mcpServers": []}'])
def test_a_strange_file_is_left_alone(tmp_path, text):
    path = tmp_path / connect.CONFIG_NAME
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="left alone"):
        connect.add_to_desktop(tmp_path, ENTRY)
    assert path.read_text(encoding="utf-8") == text
    assert not list(tmp_path.glob("*.bak"))


def test_the_command_points_at_this_install():
    entry = connect.server_entry()
    assert "--directory" in entry["args"]
    assert entry["args"][-1] == "whatsapp-agent-mcp"
