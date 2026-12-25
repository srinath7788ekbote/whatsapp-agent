"""Approve one message to one saved contact. The bridge sends it once and stops.

Nothing here talks to WhatsApp or to the bridge. It checks the person and the text and writes the
approval to a file, which `run-bridge.ps1 -SendApproved` uses up. It is deliberately not an MCP
tool, so text inside a message can never make anything go out.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import pending
from .cleanup import write_json
from .config import Config
from .store import Store

MAX_PER_DAY = 10
MAX_TEXT = 1000
SAME_AGAIN = timedelta(minutes=10)


def approval_path(cfg: Config) -> Path:
    return cfg.store_path.parent / "send-approved.json"


def log_path(cfg: Config) -> Path:
    return cfg.store_path.parent / "sent-messages.json"


def load_log(cfg: Config) -> list[dict[str, str]]:
    path = log_path(cfg)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def check(cfg: Config, store: Store, one: str, text: str, now: datetime) -> dict[str, Any]:
    """The chat, if this text may go to it.

    Raises:
        ValueError: with the reason why it may not.
    """
    chat = pending.find(cfg, store, one)
    if chat["kind"] != "direct" or not chat["saved"]:
        raise ValueError("only a saved contact can get a message, not a group or an unknown number")
    if not chat["phone"].isdigit():
        raise ValueError("WhatsApp hides this person's number")
    if not text or len(text) > MAX_TEXT:
        raise ValueError(f"the text must have 1 to {MAX_TEXT} characters")
    if pending.MASK_RE.search(text):
        raise ValueError("the text has masked words such as [number]; ask for the real ones")
    log = load_log(cfg)
    if sum(e["at"][:10] == now.date().isoformat() for e in log) >= MAX_PER_DAY:
        raise ValueError(f"{MAX_PER_DAY} messages went out today; that is the limit")
    for e in log:
        same = e["chat"] == one and e["text"] == digest(text)
        if same and now - datetime.fromisoformat(e["at"]) < SAME_AGAIN:
            raise ValueError("the same text was just sent to this person; check the phone first")
    return chat


def digest(text: str) -> str:
    """The log keeps no message text."""
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def approve(cfg: Config, store: Store, one: str, text: str, now: datetime) -> None:
    """Write the approval. It counts as sent, so an unclear result is never sent twice by accident."""
    chat = check(cfg, store, one, text, now)
    entry = {"at": now.isoformat(timespec="seconds"), "chat": one, "text": digest(text)}
    write_json(log_path(cfg), [*load_log(cfg)[-500:], entry])
    message = {
        "to": f"{chat['phone']}@s.whatsapp.net",
        "text": text,
        "approved_at": int(now.timestamp()),
    }
    write_json(approval_path(cfg), message)


def command(cfg: Config, store: Store, one: str, text: str, yes: bool) -> None:
    text, now = text.removeprefix("\ufeff").strip(), datetime.now().astimezone()
    chat = check(cfg, store, one, text, now)
    print(f"To: {chat['saved']}\nText: {text}")
    if yes:
        approve(cfg, store, one, text, now)
        print("Approved for five minutes. Not sent yet: run-bridge.ps1 -SendApproved sends it.")
    else:
        print("Only a preview. Nothing is approved or sent.")
