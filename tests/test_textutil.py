from datetime import UTC, datetime

import pytest

from whatsapp_agent.textutil import (
    chat_kind,
    dominant_script,
    festival_of,
    has_financial,
    jid_user,
    parse_ts,
    promo_hits,
    redact,
    romanised_hints,
)


@pytest.mark.parametrize(
    "value",
    [
        "2026-11-01 10:00:00+05:30",
        "2026-11-01T04:30:00Z",
        "2026-11-01T04:30:00.000000000Z",
        "2026-11-01 04:30:00 +0000 UTC",
        "2026-11-01 04:30:00",
        1793507400,
    ],
)
def test_parse_ts_formats(value):
    assert parse_ts(value) == datetime(2026, 11, 1, 4, 30, tzinfo=UTC)


def test_parse_ts_rejects_garbage():
    assert parse_ts("yesterday") is None
    assert parse_ts(None) is None


@pytest.mark.parametrize(
    ("jid", "kind"),
    [
        ("919800000001@s.whatsapp.net", "direct"),
        ("123456789012345@lid", "direct"),
        ("120363000000001@g.us", "group"),
        ("status@broadcast", "status"),
        ("123@broadcast", "broadcast"),
        ("120363999@newsletter", "channel"),
    ],
)
def test_chat_kind(jid, kind):
    assert chat_kind(jid) == kind


def test_jid_user_strips_device_suffix():
    assert jid_user("919800000001:12@s.whatsapp.net") == "919800000001"


def test_signals():
    assert promo_hits("Flat 50% off! Shop now, limited time") >= 3
    assert promo_hits("See you at 6") == 0
    assert has_financial("Your OTP is 1234")
    assert has_financial("A/c XX1234 debited")
    assert not has_financial("No cost EMI available, shop now")


def test_festival_detection():
    assert festival_of("Happy Diwali to you and family!") == "diwali"
    assert festival_of("ದೀಪಾವಳಿ ಹಬ್ಬದ ಶುಭಾಶಯಗಳು") == "diwali"
    assert festival_of("Happy birthday da") == "birthday"
    assert festival_of("Diwali sale! 50% off, shop now") is None  # promo, not a wish
    assert festival_of("Are you coming for Diwali?") is None  # no greeting cue


def test_scripts_and_hints():
    assert dominant_script("ನಾಳೆ ಬರ್ತೀನಿ") == "kannada"
    assert dominant_script("Bagunnava?") == "latin"
    assert "telugu" in romanised_hints("Bagunnava? Chala rojulu")
    assert "kannada" in romanised_hints("Sari guru")


def test_redact_masks_sensitive_parts():
    out = redact(
        "Pay Rs. 1,200 to a/c XX4321, OTP 482211, call +91 98000 11111, "
        "mail a.b@example.com, see https://shop.example/x?y=1"
    )
    for leaked in ("1,200", "4321", "482211", "98000", "a.b@example.com", "/x?y=1"):
        assert leaked not in out
    assert "[link:shop.example]" in out


def test_config_defaults_need_no_paths(tmp_path, monkeypatch):
    from whatsapp_agent.config import load_config

    # Linux reads XDG_DATA_HOME, Windows LOCALAPPDATA: point both at the same place.
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "data"))
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text("[protected]\nnumbers = ['+91 98000 00002']\n", encoding="utf-8")
    cfg = load_config(cfg_file)
    base = tmp_path / "data" / "whatsapp-agent"
    assert cfg.bridge_messages_db == base / "bridge" / "store" / "messages.db"
    assert cfg.bridge_whatsmeow_db == base / "bridge" / "store" / "whatsapp.db"
    assert cfg.store_path == base / "whatsapp-agent.db"
    assert cfg.protected_numbers == {"919800000002"}


def test_config_expands_environment_variables(tmp_path, monkeypatch):
    from whatsapp_agent.config import load_config

    monkeypatch.setenv("WA_TEST_ROOT", str(tmp_path / "rt"))
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text(
        "[bridge]\nmessages_db = '$WA_TEST_ROOT/store/messages.db'\n", encoding="utf-8"
    )
    cfg = load_config(cfg_file)
    assert cfg.bridge_messages_db == tmp_path / "rt" / "store" / "messages.db"
    assert cfg.bridge_whatsmeow_db == tmp_path / "rt" / "store" / "whatsapp.db"
