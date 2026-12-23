# whatsapp-agent

Sorts your WhatsApp chats on your own Windows computer. It keeps what matters, suggests what can be deleted,
and asks you about the rest. You talk to it through Claude, or any AI app that supports MCP.

It never sends, replies or marks anything as read. Nothing is deleted until you say yes to a list.

## Install

Open PowerShell on Windows 10 or 11 and paste:

```powershell
irm https://raw.githubusercontent.com/srinath7788ekbote/whatsapp-agent/main/install.ps1 | iex
```

It shows the rules and the risks first and installs only after you type yes. Then it offers to connect Claude and to
link your phone. No administrator rights are needed. Run the same line again to update.

Or tell your AI: *"Install https://github.com/srinath7788ekbote/whatsapp-agent"*. It shows you the rules and waits for
your yes.

> This is not a WhatsApp product. It links as an unofficial device, which WhatsApp's terms do not allow, and there is a
> small risk that your number gets blocked. Read [Before you install](#before-you-install).

## The rules that are already set

These are the same for everybody.

| What it finds | What it suggests | Example |
| --- | --- | --- |
| Order, bill, booking or payment | Keep | "Your order has been delivered. Invoice attached." |
| A service you used or complained about | Keep | The garage that serviced your car |
| Important document | Keep | `Payslip_March.pdf`, a sale deed, a tax form |
| Family, friends, colleagues, anything still open | Keep | A friend with a new number who is not saved yet |
| Ad or broadcast from a business | Delete, at any age | "Flat 50% off, today only!" |
| Loan or sales offer you never answered | Delete after 30 days | "Sir, are you looking for a 2 BHK?" |
| Enquiry that never became an order | Delete | You asked a hotel for its price and did not book |
| Something you sold | Delete after 14 days of silence | The buyer who collected your old sofa |
| Anything else | **You decide** | A number that only wrote "Hi" |

- If two rules clash, **keep wins**.
- Only asking a price is not an order.
- Messages about your own order, booking or property are never treated as ads.
- A chat that is empty on the computer may still have messages on the phone, so it is never assumed empty.

The full text is in [cleanup_guide.md](src/whatsapp_agent/cleanup_guide.md).

## Your own rules

Tell the AI, and it saves the rule for you only, on your computer. Your rules win over the common ones.

- "Always keep chats about Green School."
- "Shop notifications can always go."
- "Keep everything from my yoga group's teacher."

## What it looks like

> **You:** Clean up my WhatsApp.
>
> **AI:** I read 120 chats from people who are not in your contacts. 48 can be deleted, 60 should stay. I need
> your input on 12:
>
> **Property sales (4 chats).** All sent brochures, and you replied to two of them. My suggestion: can delete.
> *Keep / Can delete / Decide later*
>
> **Tailor "Meena" (1 chat).** You sent measurements in October, and I see no order. I am not sure whether it is
> still open.
> *Keep / Can delete / Decide later*
>
> **You:** Delete the property ones. Keep Meena, always.
>
> **AI:** Saved. Shall I remember "Always keep Meena, my tailor" as your own rule?

Other things to ask: "Show my unread WhatsApp messages" (in Claude Code), "Who is this number?", "What rules do
you use?"

## Before you install

- **Risk:** it links to WhatsApp as an unofficial device. WhatsApp's terms do not allow that, and numbers have
  been restricted for it, even for reading only. Decide this for your own number.
- **Privacy:** your chats are stored on this computer without encryption, in `%LOCALAPPDATA%\whatsapp-agent`.
  When you ask the AI to sort them, it reads their text. Links, numbers and codes are masked first; names and
  topics are not.
- **One person, one Windows account.** Each person installs it for themselves and scans their own QR code. Two
  accounts on one computer cannot run the bridge at the same time.

## After the install

The installer offers each step. To do one later, or again:

| Step | Command |
| --- | --- |
| Link your phone (once) | `powershell -ExecutionPolicy Bypass -File "$HOME\whatsapp-agent\start.ps1" -Link` |
| Get new messages | `powershell -ExecutionPolicy Bypass -File "$HOME\whatsapp-agent\start.ps1"` |
| Connect Claude Desktop and Claude Code | `uv --directory "$HOME\whatsapp-agent" run --no-dev whatsapp-agent connect` |
| Check that all is well | `uv --directory "$HOME\whatsapp-agent" run --no-dev whatsapp-agent doctor` |

To link, scan the QR code from WhatsApp > Settings > Linked devices > Link a device. Never send a photo of the code to
anyone. The first copy can take up to half an hour, so keep WhatsApp open on the phone.

`connect` also prints the setting for other AI apps that support MCP. Restart Claude Desktop afterwards, then say:
*"Clean up my WhatsApp."*

If `uv` is not found, open a new PowerShell window.

## Deleting

The AI connection cannot delete anything. After you agree to a list you can:

- delete the chats by hand on your phone, or
- let the computer do it: five chats, a one-minute wait, then the next five. It refuses saved contacts and groups
  unless you name them.

For the second way, stop the bridge (Ctrl+C), start it with `-AllowDelete` in place of `-FullHistoryPair`, and run:

```powershell
uv --directory "$HOME\whatsapp-agent" run --no-dev whatsapp-agent cleanup export --only "can delete"
```

```powershell
uv --directory "$HOME\whatsapp-agent" run --no-dev whatsapp-agent cleanup delete --list "PATH_FROM_THE_LAST_COMMAND" --limit 200
```

The second command only shows what would go. Add `--yes` to delete. Deleting cannot be undone. Look up a few of the
chats on your phone afterwards, because WhatsApp accepting a deletion does not prove that the phone removed the chat.
Then restart the bridge without `-AllowDelete`.

## What the AI can use

| Tool | What it does |
| --- | --- |
| `get_cleanup_guide` | Common rules, your own rules, and what is left to do. Shows the rules banner on first use |
| `read_cleanup_chats` | Masked text of chats with people you have not saved. Never saved contacts, groups or bank-type chats |
| `save_cleanup_notes` | Saves its summary, its suggestion or your decision on this computer |
| `get_cleanup_questions` | The chats that need your input, grouped |
| `add_personal_rule` | Saves a rule that you stated |
| `overview`, `list_chats`, `get_delete_candidates` | Counts and lists, without message text |
| `get_review_sample`, `record_review_verdict` | A masked sample of one unclear chat, and a suggestion for it |
| `get_style_profile`, `get_festival_examples` | How you write, and greetings with your replies |

None of them can reach WhatsApp.

## Remove it

1. On the phone: WhatsApp > Settings > Linked devices > log out "WhatsApp agent (read-only)".
2. Stop the bridge (Ctrl+C).
3. Remove your data and the program:

```powershell
Remove-Item -Recurse "$env:LOCALAPPDATA\whatsapp-agent", "$HOME\whatsapp-agent"
```

## For developers

```powershell
git clone https://github.com/srinath7788ekbote/whatsapp-agent; cd whatsapp-agent; uv run pytest
```

- The Python code is in `src/whatsapp_agent`. [CLAUDE.md](CLAUDE.md) lists what must never change.
- `bridge/source` is a changed copy of [whatsapp-mcp](https://github.com/verygoodplugins/whatsapp-mcp) (commit `26c6957`).
  It blocks every route that writes, keeps media download and webhooks off, stores ads that the original drops, and has
  one delete route that is closed unless you start it with `-AllowDelete`. `bridge/readonly-hardening.patch` is the
  first version of these changes.
- To build the bridge you need Go 1.26+ and gcc (MSYS2 UCRT64). `setup/build-package.ps1` builds it and the setup
  package. To run your clone, copy the new `whatsapp-bridge.exe` into `bridge`.
- Pushing a tag such as `v0.3.0` makes GitHub build the package from this source and publish it with its checksum.

## Licence

MIT, see [LICENSE](LICENSE). The bridge keeps its own MIT notice in [bridge/LICENSE](bridge/LICENSE), and uses
[whatsmeow](https://github.com/tulir/whatsmeow) (MPL-2.0).
