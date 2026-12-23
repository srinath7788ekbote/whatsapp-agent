"""The clean-up engine for a new person: common rules, questions, and their own rules."""

from __future__ import annotations

import inspect
import sqlite3

import pytest
from conftest import AMMA, BANK, COURIER, FRIEND, STRANGER, build_bridge, write_config

from whatsapp_agent import cleanup, cli, server
from whatsapp_agent.config import load_config
from whatsapp_agent.store import Store


def add_chat_settings(cfg) -> None:
    """The real bridge always has this table; the shared synthetic one does not."""
    conn = sqlite3.connect(cfg.bridge_whatsmeow_db)
    conn.execute("CREATE TABLE whatsmeow_chat_settings (chat_jid TEXT, archived INTEGER)")
    conn.commit()
    conn.close()


@pytest.fixture
def ready(cfg, capsys):
    add_chat_settings(cfg)
    assert cli.main(["--config", str(cfg.source_path), "run"]) == 0
    capsys.readouterr()
    return cfg


def test_reading_leaves_out_saved_and_protected_chats(ready):
    with Store(ready.store_path) as store:
        ids = {c["id"] for c in cleanup.chats_to_read(ready, store, 25)["chats"]}
    assert cleanup.chat_id(STRANGER) in ids
    assert not ids & {cleanup.chat_id(j) for j in (AMMA, FRIEND, BANK)}


def test_questions_hold_only_undecided_chats_and_the_user_wins(ready):
    stranger, courier = cleanup.chat_id(STRANGER), cleanup.chat_id(COURIER)
    note = {"id": stranger, "suggestion": "review", "topic": "Unknown", "summary": "Said hi."}
    with Store(ready.store_path) as store:
        cleanup.save_notes(ready, store, [note, {"id": courier, "suggestion": "can delete"}])
        groups = cleanup.questions(ready, store)["groups"]
        assert [c["id"] for g in groups for c in g["chats"]] == [stranger]
        cleanup.save_notes(ready, store, [note | {"suggestion": "keep", "by_user": True}])
        cleanup.save_notes(ready, store, [note | {"suggestion": "can delete"}])
        assert cleanup.questions(ready, store)["groups"] == []
    assert cleanup.load_notes(ready)[stranger]["suggestion"] == "keep"


def test_one_bad_note_saves_nothing(ready):
    good = {"id": cleanup.chat_id(STRANGER), "suggestion": "keep"}
    with Store(ready.store_path) as store, pytest.raises(ValueError, match="nothing saved"):
        cleanup.save_notes(ready, store, [good, {"id": "nope", "suggestion": "keep"}])
    assert cleanup.load_notes(ready) == {}


def test_personal_rules_start_empty_and_stay_with_the_person(ready):
    assert cleanup.load_rules(ready) == []
    cleanup.add_rule(ready, "Always keep  chats about\nGreen School.")
    assert cleanup.add_rule(ready, "always keep chats about green school.") == [
        "Always keep chats about Green School."
    ]
    assert cleanup.rules_path(ready).parent == ready.store_path.parent
    for bad in ("x", "y" * 301, "password: hunter22"):
        with pytest.raises(ValueError):
            cleanup.add_rule(ready, bad)


def test_nothing_is_read_or_deleted_before_contacts_sync(tmp_path, capsys):
    cfg = load_config(write_config(tmp_path, *build_bridge(tmp_path, with_contacts=False)))
    add_chat_settings(cfg)
    base = ["--config", str(cfg.source_path)]
    assert cli.main([*base, "run"]) == 0
    with Store(cfg.store_path) as store, pytest.raises(ValueError, match="address book"):
        cleanup.chats_to_read(cfg, store)
    with pytest.raises(SystemExit, match="address book"):
        cli.main([*base, "cleanup", "delete", "--chat", cleanup.chat_id(STRANGER), "--yes"])


def test_mcp_guide_has_common_and_personal_rules(ready, monkeypatch):
    monkeypatch.setenv("WHATSAPP_AGENT_CONFIG", str(ready.source_path))
    cleanup.add_rule(ready, "Always keep chats about Green School.")
    result = server.get_cleanup_guide()
    assert "Asking the user" in result["guide"]
    assert result["personal_rules"] == ["Always keep chats about Green School."]
    assert result["status"]["contacts synced"] is True
    assert (
        server.save_cleanup_notes(
            [server.CleanupNote(id=cleanup.chat_id(STRANGER), suggestion="review", topic="Unknown")]
        )["saved"]
        == 1
    )
    assert server.get_cleanup_questions()["groups"][0]["topic"] == "Unknown"


def test_the_mcp_server_never_reaches_the_delete_code():
    source = inspect.getsource(server)
    assert not [
        w for w in ("run_delete", "cmd_delete", "delete_chats", "cleanup.main") if w in source
    ]


def test_banner_is_offered_only_before_the_first_use(ready, monkeypatch):
    monkeypatch.setenv("WHATSAPP_AGENT_CONFIG", str(ready.source_path))
    assert "RULES THAT ARE ALREADY SET" in server.get_cleanup_guide()["show_this_banner_first"]
    cleanup.add_rule(ready, "Always keep chats about Green School.")
    assert "show_this_banner_first" not in server.get_cleanup_guide()


def test_guide_and_banner_work_before_the_phone_is_linked(tmp_path, monkeypatch):
    path = write_config(tmp_path, tmp_path / "messages.db", tmp_path / "whatsapp.db")
    monkeypatch.setenv("WHATSAPP_AGENT_CONFIG", str(path))
    result = server.get_cleanup_guide()
    assert "show_this_banner_first" in result
    assert "link the phone" in result["status"]["not ready"]
