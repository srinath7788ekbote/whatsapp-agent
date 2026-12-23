# whatsapp-agent — notes for Claude Code

Sorts WhatsApp chats on the owner's computer. **Installing it for somebody? Follow `AGENTS.md`, not this file.**
This file is for changing the code. The owner's own notes are in `CLAUDE.local.md`, which git ignores.

| Phase | State |
| --- | --- |
| 1. Read-only copy, sorting, style profile, MCP server | built |
| 2. Approved deletion in batches; common rules, questions and personal rules; setup package | built |
| Festival replies (draft first) | not built |

## Keep everything in step (every change, every phase)

Nothing may be left out or out of date. Before you call a change done, go through the table, and say which places
you updated and which needed nothing.

| When this changes | Update |
| --- | --- |
| A rule for everybody | `cleanup_guide.md`, `cleanup_banner.txt`, `INSTRUCTIONS` in `server.py`, the README rules table with an example |
| One person's own rule | nothing here: `cleanup add-rule` on their computer |
| A safety rule | this file; also `AGENTS.md` if it matters when installing or using it |
| An MCP tool | `server.py`, the README tool table, `EXPECTED_TOOLS` |
| A command or option | README, `AGENTS.md`, `install.ps1`, `start.ps1`, `run-bridge.ps1` help |
| The bridge (`bridge/source`) | its tests, README if people notice it |
| A new phase | the phase table above, README, banner (what it does, risk), `description` and version in `pyproject.toml` and `__init__.py` |
| Anything that is shipped | a new version, then the tag `v<version>`: GitHub builds and publishes the package that `install.ps1` downloads |

`tests/test_in_step.py` catches much of this, including an old setup package. It cannot judge whether a text is
still true, so read those yourself.

## Invariants in the code (do not break without the owner's explicit instruction)

- Nothing in `src/whatsapp_agent` may send, react, mark read, archive or delete anything in WhatsApp,
  or call the bridge's HTTP API, with two exceptions: `cli.probe_write_route`, which only issues a GET,
  and `delete_chats.py`, which only calls `POST /api/delete-chat`.
- Deletion covers only chats from a list the owner approved in chat, never saved contacts, groups or
  protected chats, except single chats the owner named, passed as `-DeleteExceptions` for one bridge run. It runs in batches of 5 with a minute between them and stops at the first error.
  The bridge refuses it unless started with `run-bridge.ps1 -AllowDelete`. Never expose it as an MCP tool.
- The bridge databases are opened only through `bridge_source.connect_readonly` (mode=ro + query_only).
- `server.py` exposes read tools only. `tests/test_server_and_cli.py::test_mcp_exposes_only_read_tools`
  pins the tool list; adding a tool means updating that test on purpose.
- A Claude suggestion (`record_review_verdict`) only applies to review-bucket chats and only to
  delete or keep. User decisions always win.
- `get_review_sample` is refused for keep, protected and ignore chats, so Claude never reads a
  sample of a family or bank chat. (Redacted festival greetings and your own messages do reach it.)
- Clean-up rules have two homes. `cleanup_guide.md` holds the rules that fit everybody and must not name a
  person, place or company the user deals with. One person's own rules live in `cleanup-rules.txt` in
  their data folder. The MCP server may read unsaved one-to-one chats (redacted, never saved, protected or
  group chats), save notes and add a personal rule, all local. It never offers deletion.
- Style profiles use only `from_me = 1` messages. Anything shown to Claude from other people is redacted.
- The bridge patch is deny-by-default: new upstream routes stay blocked until added to the allowlist.
- Personal data lives only under `%LOCALAPPDATA%\whatsapp-agent`; never under OneDrive or in this repo.

## Conventions

- No AI signature in commits, pull requests, comments or docs: no `Co-Authored-By` line for an AI, no "generated with".
- Never edit a test to get a pass, and never loosen `bridge/source/readonly_guard.go`.
- uv, src-layout, Python 3.11+, ruff line length 100.
- Run `uv run pytest` and `uv run ruff check .` before calling anything done.

## Planned: festival replies

Draft-first festival replies: drafter has no send capability; approval path is the only sender;
rate limit 10–15/hour with 2–10 minute gaps; saved contacts who wrote first; groups off by default.
