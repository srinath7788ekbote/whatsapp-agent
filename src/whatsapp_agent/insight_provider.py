"""Where the AI's answers come from. The rest of the code only knows `Provider`.

A provider gets the instructions, the JSON schema of the answer and the data, and gives back text.
The text is checked by the caller, so a provider needs no checks of its own. To add one, such as the
Claude API or a model on this computer, write a class with `name` and `ask`, and add it to `PROVIDERS`.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, Protocol

from .config import Config
from .watch import JudgeUnavailable, run_claude


class Provider(Protocol):
    name: str

    def ask(self, system: str, schema: dict[str, Any], data: dict[str, Any]) -> str:
        """The answer as JSON text.

        Raises:
            JudgeUnavailable: if there is no answer now, so that it is tried again later.
        """
        ...


class ClaudeCode:
    """Claude Code on this computer, without tools. It uses the owner's plan and needs no API key."""

    def __init__(self, model: str):
        self.model, self.name = model, f"claude-code:{model}"

    def ask(self, system: str, schema: dict[str, Any], data: dict[str, Any]) -> str:
        return json.dumps(run_claude(system, schema, data, self.model)[0], ensure_ascii=False)


class Mock:
    """Fixed answers, for tests and for a trial without AI. Without any, it finds nothing."""

    name = "mock"

    def __init__(self, *answers: str | dict[str, Any] | Exception):
        self.answers = list(answers)
        self.seen: list[dict[str, Any]] = []

    def ask(self, system: str, schema: dict[str, Any], data: dict[str, Any]) -> str:
        self.seen.append(data)
        if not self.answers:
            empty = {"summary": "Not analysed: the mock provider is on.", "items": []}
            return json.dumps(empty | {"withdrawn": []})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, str) else json.dumps(answer)


PROVIDERS: dict[str, Callable[[Config], Provider]] = {
    "claude-code": lambda cfg: ClaudeCode(cfg.insights.model),
    "mock": lambda cfg: Mock(),
}


def get_provider(cfg: Config) -> Provider:
    """The provider named in the settings."""
    if cfg.insights.provider not in PROVIDERS:
        known = ", ".join(PROVIDERS)
        raise ValueError(f"unknown AI provider {cfg.insights.provider!r}; use one of: {known}")
    return PROVIDERS[cfg.insights.provider](cfg)


__all__ = ["ClaudeCode", "JudgeUnavailable", "Mock", "Provider", "get_provider"]
