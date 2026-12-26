"""Fails when a change was made in one place and forgotten in another. See CLAUDE.md."""

from __future__ import annotations

import asyncio
import re
import tomllib
import zipfile
from pathlib import Path

import pytest

import whatsapp_agent
from whatsapp_agent import cleanup, insight_models, server

ROOT = Path(__file__).parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")

# Every common rule, as a word that each text must use. Add a line for each new common rule.
COMMON_RULES = {
    "orders are kept": r"\border",
    "bookings are kept": r"\bbooking",
    "used services are kept": r"\bservice",
    "complaints are kept": r"\bcomplain",
    "documents are kept": r"\bdocument",
    "family is kept": r"\bfamily\b",
    "open matters are kept": r"\bstill open\b",
    "ads can go": r"\bads?\b",
    "loan offers can go": r"\bloan",
    "old enquiries can go": r"\benquir",
    "sold items can go": r"\bsold\b",
    "offers wait 30 days": r"\b30 days\b",
    "sales wait 14 days": r"\b14 days\b",
    "keep wins": r"\bkeep\W+wins\b",
    "the user can decide later": r"\bdecide later\b",
    "personal rules win": r"\b(personal|own) rules\b",
}


@pytest.mark.parametrize("rule", COMMON_RULES)
def test_every_common_rule_is_in_every_text(rule):
    texts = {
        "cleanup_guide.md": cleanup.guide_text(),
        "cleanup_banner.txt": cleanup.banner_text(),
        "server.INSTRUCTIONS": server.INSTRUCTIONS,
        "README.md": README,
    }
    missing = [n for n, t in texts.items() if not re.search(COMMON_RULES[rule], t, re.IGNORECASE)]
    assert not missing


def test_readme_lists_exactly_the_mcp_tools():
    table = README.split("## What the AI can use")[1].split("\n## ")[0]
    first_cells = [line.split("|")[1] for line in table.splitlines() if line.startswith("| `")]
    listed = {name for cell in first_cells for name in re.findall(r"`(\w+)`", cell)}
    assert listed == {t.name for t in asyncio.run(server.mcp.list_tools())}


def test_install_command_is_the_same_everywhere():
    command = "irm https://raw.githubusercontent.com/srinath7788ekbote/whatsapp-agent/main/install.ps1 | iex"
    for name in ("README.md", "AGENTS.md", "install.ps1"):
        assert command in (ROOT / name).read_text(encoding="utf-8"), name


def test_versions_match():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["version"] == whatsapp_agent.__version__


def test_setup_package_is_current():
    package = ROOT / "dist" / "whatsapp-agent-setup.zip"
    if not package.exists():
        pytest.skip("no setup package built here")
    want = {f"src/whatsapp_agent/{p.name}": p for p in (ROOT / "src/whatsapp_agent").glob("*.*")}
    want |= {n: ROOT / n for n in ("README.md", "LICENSE", "pyproject.toml", "uv.lock")}
    want |= {n: ROOT / n for n in ("install.ps1", "start.ps1", "AGENTS.md")}
    want |= {"CLAUDE.md": ROOT / "AGENTS.md"}
    want |= {f"bridge/{n}": ROOT / "bridge" / n for n in ("run-bridge.ps1", "send-message.ps1")}
    want |= {f"bridge/source/{p.name}": p for p in (ROOT / "bridge/source").glob("*.go")}
    with zipfile.ZipFile(package) as z:
        packed = {n.replace("\\", "/"): z.read(n) for n in z.namelist()}
    old = [name for name, path in want.items() if packed.get(name) != path.read_bytes()]
    assert not old, "run setup/build-package.ps1; these changed since the last package"


def test_the_example_in_the_docs_has_the_real_shape():
    text = (ROOT / "docs" / "conversation-insights.md").read_text(encoding="utf-8")
    _, answer, shown = re.findall(r"```json\n(.*?)```", text, re.DOTALL)
    insight_models.Found.model_validate_json(answer)
    insight_models.ConversationInsight.model_validate_json(shown)


def shared_files() -> list[Path]:
    """Every file that goes into git: no ignored folder and no ignored personal file."""
    skip = {".git", ".venv", "dist", "__pycache__", ".pytest_cache", ".ruff_cache"}
    own = {"CLAUDE.local.md", "personal-words.txt"}
    return [
        p
        for p in ROOT.rglob("*")
        if p.is_file()
        and not skip & set(p.relative_to(ROOT).parts)
        and p.name not in own
        and p.suffix != ".exe"
    ]


def test_no_ai_signature_in_the_repo():
    marks = r"co-authored-by|noreply@anthropic|(generated|written|created) (with|by) (an )?(ai|claude)\b"
    signed = [
        str(p.relative_to(ROOT))
        for p in shared_files()
        if p.resolve() != Path(__file__).resolve()
        and p.name != "CLAUDE.md"  # states the rule itself
        and re.search(marks, p.read_text(encoding="utf-8", errors="ignore"), re.IGNORECASE)
    ]
    assert not signed


def test_no_personal_words_in_the_repo():
    """Owners list their name, number and places in personal-words.txt, which git ignores."""
    words_file = ROOT / "personal-words.txt"
    if not words_file.exists():
        pytest.skip("no personal-words.txt here")
    words = [w.casefold() for w in words_file.read_text(encoding="utf-8").splitlines() if w.strip()]
    found = []
    for p in shared_files():
        text = p.read_text(encoding="utf-8", errors="ignore").casefold()
        text = re.sub(r"\w+/whatsapp-agent\b", "", text)  # the public GitHub address
        if p == ROOT / "LICENSE":
            text = re.sub(r"copyright \(c\) .*", "", text)  # the holder is named on purpose
        found += [(str(p.relative_to(ROOT)), w) for w in words if w in text]
    assert not found
