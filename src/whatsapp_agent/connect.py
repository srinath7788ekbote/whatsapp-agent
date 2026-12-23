"""Add the MCP server to Claude Desktop and Claude Code on this computer."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

NAME = "whatsapp-agent"
CONFIG_NAME = "claude_desktop_config.json"


def server_entry() -> dict[str, Any]:
    """The command that starts the MCP server from this install folder."""
    root = Path(__file__).resolve().parents[2]
    if not (root / "pyproject.toml").is_file():
        raise ValueError(f"{root} is not the install folder; run this from there with uv")
    uv = os.environ.get("UV") or shutil.which("uv") or "uv"
    return {
        "command": uv,
        "args": ["--directory", str(root), "run", "--no-dev", "whatsapp-agent-mcp"],
    }


def desktop_folders() -> list[Path]:
    """Claude Desktop's settings folders: the normal one, and the packaged-app kind."""
    found = []
    if appdata := os.environ.get("APPDATA"):
        found.append(Path(appdata) / "Claude")
    if local := os.environ.get("LOCALAPPDATA"):
        found += (Path(local) / "Packages").glob("Claude_*/LocalCache/Roaming/Claude")
    return [p for p in found if p.is_dir()]


def add_to_desktop(folder: Path, entry: dict[str, Any]) -> str:
    """Add the server to one settings file, and keep a copy of the old file."""
    path = folder / CONFIG_NAME
    settings: Any = {}
    if path.exists():
        text = path.read_text(encoding="utf-8-sig")
        try:
            settings = json.loads(text) if text.strip() else {}
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path} is not valid JSON, so it was left alone: {exc}") from exc
    if not isinstance(settings, dict) or not isinstance(settings.get("mcpServers", {}), dict):
        raise ValueError(f"{path} has an unexpected form, so it was left alone")
    if settings.get("mcpServers", {}).get(NAME) == entry:
        return f"Claude Desktop: already connected ({path})"
    if path.exists():
        shutil.copy2(path, path.with_name(f"{CONFIG_NAME}.{time.strftime('%Y%m%d-%H%M%S')}.bak"))
    settings.setdefault("mcpServers", {})[NAME] = entry
    fresh = path.with_suffix(".tmp")
    fresh.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    fresh.replace(path)
    return f"Claude Desktop: connected. Restart Claude Desktop. ({path})"


def add_to_claude_code(entry: dict[str, Any]) -> str | None:
    """Use Claude Code's own command, if it is installed."""
    claude = shutil.which("claude")
    if not claude:
        return None
    command = [claude, "mcp", "add", "--scope", "user", NAME, "--", entry["command"]]
    done = subprocess.run(
        [*command, *entry["args"]], capture_output=True, text=True, encoding="utf-8", check=False
    )
    output = (done.stdout + done.stderr).strip()
    if done.returncode == 0:
        return "Claude Code: connected."
    if "already exists" in output:
        return "Claude Code: already connected."
    raise ValueError(f"Claude Code refused: {output}")


def main() -> int:
    """Connect every Claude app that is found, and print the setting for any other AI app."""
    entry = server_entry()
    failed = False
    lines: list[str] = []
    steps = [lambda f=folder: add_to_desktop(f, entry) for folder in desktop_folders()]
    for step in [*steps, lambda: add_to_claude_code(entry)]:
        try:
            if line := step():
                lines.append(line)
        except (OSError, ValueError) as exc:
            failed = True
            lines.append(f"FAILED: {exc}")
    print("\n".join(lines) or "No Claude app was found on this computer.")
    print("\nFor any other AI app that supports MCP, add this to its settings:")
    print(json.dumps({"mcpServers": {NAME: entry}}, indent=2))
    return 1 if failed else 0
