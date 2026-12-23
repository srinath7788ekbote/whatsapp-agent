"""Delete chats the owner approved, in small batches, through the bridge.

This is the only module that may change anything in WhatsApp. It can call one
route, POST /api/delete-chat, which the bridge refuses unless the owner started
it with `run-bridge.ps1 -AllowDelete`. It is deliberately not an MCP tool, so
text inside a message can never trigger a deletion.
"""

from __future__ import annotations

import json
import random
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass

BATCH_SIZE = 5
BATCH_PAUSE = 60.0
CHAT_GAP = (3.0, 7.0)
# The chat changed after approval (409) or was saved as a contact meanwhile (403 from the handler).
_SKIP_MESSAGES = ("the chat changed", "saved contacts are never deleted")


@dataclass(frozen=True)
class Target:
    """One approved chat. `last_id` is its newest message, empty for an empty chat."""

    chat_id: str
    jid: str
    last_id: str
    label: str


class DeleteFailed(RuntimeError):
    """The bridge or WhatsApp refused; the whole run stops."""


def post_delete(api_url: str, token: str, target: Target, timeout: float = 50.0) -> bool:
    """Ask the bridge to delete one chat.

    Returns:
        True when deleted, False when the chat must be skipped.

    Raises:
        DeleteFailed: for any other answer, so that the run stops at the first problem.
    """
    req = urllib.request.Request(
        f"{api_url}/delete-chat",
        data=json.dumps({"chat_jid": target.jid, "last_message_id": target.last_id}).encode(),
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # loopback, no proxy
    try:
        with opener.open(req, timeout=timeout) as resp:
            if not json.load(resp).get("success"):
                raise DeleteFailed("the bridge did not confirm the deletion")
            return True
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        if any(text in body for text in _SKIP_MESSAGES):
            return False
        raise DeleteFailed(f"bridge answered {exc.code}: {body[:300]}") from exc
    except (OSError, ValueError) as exc:
        raise DeleteFailed(f"no clear answer from the bridge: {exc}") from exc


def run_batches(
    targets: Iterable[Target],
    delete: Callable[[Target], bool],
    on_result: Callable[[Target, bool], None],
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[int, int]:
    """Delete targets five at a time with a one-minute pause between batches.

    `on_result` runs after every chat, so progress survives a stop. Any
    DeleteFailed ends the run at once.
    """
    todo = list(targets)
    deleted = skipped = 0
    for i, target in enumerate(todo):
        if i:
            sleep(BATCH_PAUSE if i % BATCH_SIZE == 0 else random.uniform(*CHAT_GAP))
        done = delete(target)
        on_result(target, done)
        deleted, skipped = deleted + done, skipped + (not done)
    return deleted, skipped
