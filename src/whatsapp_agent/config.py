"""Configuration: where the bridge's databases are, where the agent keeps its own
store, which chats are protected, and how contacts map to relationships."""

from __future__ import annotations

import os
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# Matched case-insensitively against chat, contact and business names.
# A match puts the chat in Protected: it is never listed for deletion.
DEFAULT_PROTECTED_NAME_PATTERNS: tuple[str, ...] = (
    r"\bbank\b",
    r"\binsurance\b",
    r"\bhdfc\b",
    r"\bicici\b",
    r"\bsbi\b",
    r"\baxis\b",
    r"\bkotak\b",
    r"\bidfc\b",
    r"\byes ?bank\b",
    r"\blic\b",
    r"\backo\b",
    r"\bmax life\b",
    r"\bbajaj\b",
    r"\btata aia\b",
    r"\bpaytm\b",
    r"\bphonepe\b",
    r"\bg ?pay\b",
    r"\bgoogle pay\b",
    r"\bamazon pay\b",
    r"\bcred\b",
    r"\birctc\b",
    r"\bepfo\b",
    r"\bincome ?tax\b",
    r"\buidai\b",
    r"\baadhaar\b",
    r"\bdigilocker\b",
    r"\bzerodha\b",
    r"\bgroww\b",
)


def _app_dir(kind: str) -> Path:
    """Per-user config or data directory, outside OneDrive.

    On Windows both live in %LOCALAPPDATA%\\whatsapp-agent: local, not roaming, not
    synced, so the config (protected numbers, contact names) never leaves the machine.
    """
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "whatsapp-agent"
    if kind == "config":
        return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "whatsapp-agent"
    return (
        Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "whatsapp-agent"
    )


def default_config_path() -> Path:
    env = os.environ.get("WHATSAPP_AGENT_CONFIG")
    return Path(env) if env else _app_dir("config") / "config.toml"


def default_data_dir() -> Path:
    return _app_dir("data")


def default_bridge_dir() -> Path:
    """Where run-bridge.ps1 runs the bridge by default; it keeps state in store\\ there."""
    return default_data_dir() / "bridge"


def _path(value: object, default: Path) -> Path:
    """A configured path with %VAR% / $VAR and ~ expanded, or the default."""
    if not value:
        return default
    return Path(os.path.expanduser(os.path.expandvars(str(value))))


def _setting(env: str, section: dict, key: str, default: object) -> object:
    """An environment variable first, then the config file, then the default."""
    value = os.environ.get(env, "").strip()
    return value or section.get(key, default)


def _yes(value: object) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def _protected_number(value: object) -> str:
    """Digits of a protected number, without a leading 0 or 00. Raises if it cannot be one."""
    number = digits(str(value)).lstrip("0")
    if len(number) < 8:
        raise ValueError(
            f"Invalid protected number {value!r} in the config: use the full number with country code."
        )
    return number


@dataclass(frozen=True)
class InsightSettings:
    """How conversations are analysed. Nothing is analysed until the owner starts it."""

    provider: str = "claude-code"
    model: str = "sonnet"
    timezone: str = "Asia/Kolkata"
    daily_limit: int = 30
    verify: bool = False


@dataclass(frozen=True)
class Config:
    bridge_messages_db: Path
    bridge_whatsmeow_db: Path
    bridge_api_url: str
    store_path: Path
    export_dir: Path
    protected_numbers: frozenset[str] = frozenset()
    protected_name_patterns: tuple[re.Pattern[str], ...] = ()
    relationships: dict[str, tuple[str, ...]] = field(default_factory=dict)
    source_path: Path | None = None
    insights: InsightSettings = InsightSettings()
    style_skill: str = ""  # path or pattern of the owner's own writing skill
    style_section: str = "WhatsApp"

    def is_protected_number(self, phone: str) -> bool:
        """True for a listed number; one typed without its country code matches by its ending."""
        return any(
            phone == n or (len(n) <= 10 and phone.endswith(n)) for n in self.protected_numbers
        )

    def is_protected_name(self, *names: str | None) -> bool:
        return any(p.search(n) for n in names if n for p in self.protected_name_patterns)

    def onedrive_paths(self) -> list[Path]:
        """Configured paths that sit inside a OneDrive folder (should be none)."""
        paths = [
            self.bridge_messages_db,
            self.bridge_whatsmeow_db,
            self.store_path,
            self.export_dir,
        ]
        return [p for p in paths if "onedrive" in str(p).lower()]


def load_config(path: Path | None = None) -> Config:
    """Load the TOML config. Raises FileNotFoundError if it does not exist."""
    path = path or default_config_path()
    if not path.exists():
        raise FileNotFoundError(f"No config at {path}. Run `whatsapp-agent init-config` first.")
    with path.open("rb") as fh:
        raw = tomllib.load(fh)

    bridge = raw.get("bridge", {})
    store = raw.get("store", {})
    protected = raw.get("protected", {})
    rel = raw.get("relationships", {})
    insights = raw.get("insights", {})
    writing = raw.get("writing", {})

    data_dir = default_data_dir()
    messages_db = _path(bridge.get("messages_db"), default_bridge_dir() / "store" / "messages.db")
    whatsmeow_db = _path(bridge.get("whatsmeow_db"), messages_db.with_name("whatsapp.db"))

    patterns = list(protected.get("name_patterns", []))
    if protected.get("extend_defaults", True):
        patterns = list(DEFAULT_PROTECTED_NAME_PATTERNS) + patterns

    return Config(
        bridge_messages_db=messages_db,
        bridge_whatsmeow_db=whatsmeow_db,
        bridge_api_url=str(bridge.get("api_url", "http://127.0.0.1:8080/api")).rstrip("/"),
        store_path=_path(store.get("path"), data_dir / "whatsapp-agent.db"),
        export_dir=_path(store.get("export_dir"), data_dir / "exports"),
        protected_numbers=frozenset(_protected_number(n) for n in protected.get("numbers", [])),
        protected_name_patterns=tuple(re.compile(p, re.IGNORECASE) for p in patterns),
        relationships={
            str(label): tuple(str(x) for x in members) for label, members in rel.items()
        },
        source_path=path,
        insights=InsightSettings(
            provider=str(_setting("WHATSAPP_AGENT_PROVIDER", insights, "provider", "claude-code")),
            model=str(_setting("WHATSAPP_AGENT_MODEL", insights, "model", "sonnet")),
            timezone=str(_setting("WHATSAPP_AGENT_TIMEZONE", insights, "timezone", "Asia/Kolkata")),
            daily_limit=int(_setting("WHATSAPP_AGENT_DAILY_LIMIT", insights, "daily_limit", 30)),
            verify=_yes(_setting("WHATSAPP_AGENT_VERIFY", insights, "verify", False)),
        ),
        style_skill=str(_setting("WHATSAPP_AGENT_STYLE_SKILL", writing, "skill_file", "")),
        style_section=str(writing.get("skill_section", "WhatsApp")),
    )


EXAMPLE_CONFIG = r"""# whatsapp-agent configuration. Keep every path OUTSIDE OneDrive.
# Paths may use %LOCALAPPDATA%, %USERPROFILE% or ~. Commented lines show the defaults.

[bridge]
# run-bridge.ps1 runs the bridge in %LOCALAPPDATA%\whatsapp-agent\bridge; it keeps state in store\.
# messages_db = '%LOCALAPPDATA%\whatsapp-agent\bridge\store\messages.db'
# whatsmeow_db = '%LOCALAPPDATA%\whatsapp-agent\bridge\store\whatsapp.db'
# Used only by `whatsapp-agent doctor` to confirm the write routes are blocked.
api_url = 'http://127.0.0.1:8080/api'

[store]
# The agent's own database and the CSV exports.
# path = '%LOCALAPPDATA%\whatsapp-agent\whatsapp-agent.db'
# export_dir = '%LOCALAPPDATA%\whatsapp-agent\exports'

[protected]
# Chats that never enter the Delete bucket.
# Numbers with country code; spaces, + and dashes are ignored.
numbers = []
# Extra case-insensitive regexes for chat, contact or business names.
name_patterns = []
# Also use the built-in list (banks, insurers, payment apps, government services).
extend_defaults = true

[relationships]
# Contact names (as saved on your phone) or numbers. Used to split the style profile.
family = []
friends = []
work = []
managers = []
leadership = []

[insights]
# What `whatsapp-agent insights` uses. Each line also has an environment variable, which wins:
# WHATSAPP_AGENT_PROVIDER, _MODEL, _TIMEZONE, _DAILY_LIMIT and _VERIFY.
# provider = 'claude-code'   # Claude Code on this computer, or 'mock' for a trial without AI
# model = 'sonnet'
# timezone = 'Asia/Kolkata'  # "tomorrow" is counted in this time zone
# daily_limit = 30           # questions to the AI per day
# verify = false             # true asks a second time about doubtful findings

[writing]
# Your own writing skill, if you have one. A * is allowed; the newest match is used.
# skill_file = '%USERPROFILE%\.claude\skills\my-style\SKILL.md'
# skill_section = 'WhatsApp'  # only this "## " part of the file is used
"""
