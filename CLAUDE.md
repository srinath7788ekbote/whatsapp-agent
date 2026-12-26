# whatsapp-agent — notes for Claude Code

Sorts WhatsApp chats on the owner's computer. **Installing it for somebody? Follow `AGENTS.md`, not this file.**
This file is for changing the code. The owner's own notes are in `CLAUDE.local.md`, which git ignores.

| Phase | State |
| --- | --- |
| 1. Read-only copy, sorting, style profile, MCP server | built |
| 2. Approved deletion in batches; common rules, questions and personal rules; setup package | built |
| 3. Live ad watcher: one-week trial that judges and lists, deletes nothing | built |
| Live ad watcher that deletes | not built; needs the owner's yes after the trial |
| Sorting chats into WhatsApp lists | built: plan and fill; automatic with `-ListAuto`, off by default |
| Who waits for a reply, and drafts that the owner sends by hand | built |
| Live alerts: a pop-up when a chat waits for the owner, with a reply to choose | built, off until started |
| Conversation insights: questions, requests, promises and dates, checked against the messages | built, off until started; groups are left out |
| Drafts in the owner's style for each person, checked, learning from edits | built; every draft waits for the owner |
| Sending one approved text to one saved contact | built, one message for each start of the bridge |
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
- Sending (asked for by the owner on 2026-12-25) is one text to one saved contact for each yes to that person and exact
  text. `send_message.py` only writes the approval; the bridge sends it once with `run-bridge.ps1 -SendApproved` and stops
  (`send_message.go`). The approval is removed before the message leaves and lasts five minutes. At most 10 a day, never a
  group, no retry after an unclear result. No HTTP route, no MCP tool, never from `alerts.py`, and `/api/send` stays blocked.
- Deletion covers only chats from a list the owner approved in chat, never saved contacts, groups or
  protected chats, except single chats the owner named, passed as `-DeleteExceptions` for one bridge run. It runs in batches of 5 with a minute between them and stops at the first error.
  The bridge refuses it unless started with `run-bridge.ps1 -AllowDelete`. Never expose it as an MCP tool.
- The bridge may make or delete one list, or change one chat in one list, per start, only with `run-bridge.ps1 -ListAction` and only for the list
  and chat the owner named (`chat_list.go`). `fill` adds the chats of the plan that `lists.py` wrote and the owner
  approved, 20 at a time, and stops at the first error; it never takes a chat out.
  `-ListAuto` (`chat_list_auto.go`) applies changes of the plan that `lists-watch` writes. It only moves chats between
  the planned lists, leaves the owner's own changes and deleted lists alone, never runs with `-AllowDelete`, and stops at
  a refused change or when more than 20 chats would move at once. It has no HTTP route, and `readonly_guard.go` stays as it is.
- `watch.py` must not be able to delete or call the bridge. Fixed rules only protect; Claude runs without tools, and
  its answer alone never deletes a chat or saves a rule.
- The bridge databases are opened only through `bridge_source.connect_readonly` (mode=ro + query_only).
- `pending.py` reads chats with saved contacts, because the owner asked for it: masked, recent, only where the other side
  wrote last. Of a group it shows only messages addressed to the owner. Protected chats are named, never read, and
  messages about one-time codes are hidden. It never talks to the bridge.
- `open_draft` only opens `whatsapp://send` on this computer, after a yes to the exact text. The owner presses Send. Never
  use a web address for it, and never add a way to press Send there.
- `alerts.py` follows the same rules as `pending.py` and only shows a pop-up. Claude gets no tools there. A button may only
  hold a `whatsapp://send` address built by `pending.draft_url`, or open the chat without text; the pop-up shows the
  whole reply, and every text in it is escaped. It never sends, settles a chat or saves a rule.
  It learns only from messages the owner sent themselves after an alert in a one-to-one chat, never from other people's
  text, and leaves out an answer that `clean()` would mask. The owner can list and remove what it learned.
- `insights.py` reads one-to-one chats, never groups or protected ones, and only after the owner started it. It analyses, checks
  and stores in its own tables, and never acts on a finding: no sending, no draft, no payment, no calendar. An answer of the AI is
  only a claim: `insight_check.py` may drop it or make it weaker, never stronger. A rejected answer is never saved.
  Logs and error codes hold no names and no message text.
- `writing.py` learns style only from `from_me = 1` messages and from the owner's edits of drafts, and one edit teaches nothing. It
  never sends. What the owner stated, what was observed and what is assumed stay apart, and a missing writing skill is always said.
- `server.py` exposes no tool that sends or deletes. `tests/test_server_and_cli.py::test_mcp_exposes_only_read_tools`
  pins the tool list; adding a tool means updating that test on purpose.
- A Claude suggestion (`record_review_verdict`) only applies to review-bucket chats and only to
  delete or keep. User decisions always win.
- `get_review_sample` is refused for keep, protected and ignore chats, so the clean-up never reads a
  sample of a family or bank chat. (Redacted festival greetings and your own messages do reach it.)
- Clean-up rules have two homes. `cleanup_guide.md` holds the rules that fit everybody and must not name a
  person, place or company the user deals with. One person's own rules live in `cleanup-rules.txt` in
  their data folder. For the clean-up the MCP server may read unsaved one-to-one chats (redacted, never saved, protected or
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

Build on `send_message.py`, and ask the owner about the limits first. Draft-first festival replies: drafter has no send capability; approval path is the only sender;
rate limit 10–15/hour with 2–10 minute gaps; saved contacts who wrote first; groups off by default.
