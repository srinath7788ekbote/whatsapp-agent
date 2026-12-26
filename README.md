<div align="center">

<img src="assets/readme/logo.svg" width="96" height="96" alt="whatsapp-agent logo: a chat bubble with three sorted lines">

# whatsapp-agent

**Sorts your WhatsApp chats on your own Windows computer.**<br>
It keeps what matters, suggests what can be deleted, and asks you about the rest.<br>
You talk to it through Claude, or any AI app that supports MCP.

[![Tests](https://img.shields.io/github/actions/workflow/status/srinath7788ekbote/whatsapp-agent/test.yml?branch=main&style=flat-square&label=tests)](https://github.com/srinath7788ekbote/whatsapp-agent/actions/workflows/test.yml)
[![Release](https://img.shields.io/github/v/release/srinath7788ekbote/whatsapp-agent?style=flat-square)](https://github.com/srinath7788ekbote/whatsapp-agent/releases)
[![Windows 10 and 11](https://img.shields.io/badge/Windows-10%20%7C%2011-17624f?style=flat-square)](#install)
[![MIT licence](https://img.shields.io/badge/licence-MIT-17624f?style=flat-square)](LICENSE)

<a href="#install"><img src="assets/readme/button-install.svg" height="44" alt="Install"></a>
<a href="#the-rules-that-are-already-set"><img src="assets/readme/button-rules.svg" height="44" alt="See the rules"></a>
<a href="#before-you-install"><img src="assets/readme/button-risks.svg" height="44" alt="Know the risks"></a>

[Example](#how-a-clean-up-goes) · [Your own rules](#your-own-rules) · [Deleting](#deleting) · [Who waits for you](#who-waits-for-your-reply) · [Still open](#what-is-still-open) · [Your style](#replies-in-your-style) · [Live alerts](#live-alerts) · [Sending](#send-one-message) · [Live ad watcher](#live-ad-watcher-trial) · [AI tools](#what-the-ai-can-use) · [Remove it](#remove-it) · [For developers](#for-developers)

<br>

<table>
<tr>
<td align="center" width="33%">
<img src="assets/readme/icons/keep.svg" width="36" height="36" alt=""><br>
<b>Keep</b><br>
Orders, bills, bookings, documents, family and friends
</td>
<td align="center" width="33%">
<img src="assets/readme/icons/ask.svg" width="36" height="36" alt=""><br>
<b>Asks you</b><br>
Anything unclear, such as a number that only wrote "Hi"
</td>
<td align="center" width="33%">
<img src="assets/readme/icons/go.svg" width="36" height="36" alt=""><br>
<b>Can go</b><br>
Ads, old sales offers, enquiries that led nowhere
</td>
</tr>
<tr>
<td align="center" width="33%">
<img src="assets/readme/icons/computer.svg" width="36" height="36" alt=""><br>
<b>On your computer</b><br>
Your chats are stored here. The AI you use reads their masked text
</td>
<td align="center" width="33%">
<img src="assets/readme/icons/mute.svg" width="36" height="36" alt=""><br>
<b>Silent by itself</b><br>
A message goes out only after your yes to the person and the exact text
</td>
<td align="center" width="33%">
<img src="assets/readme/icons/lock.svg" width="36" height="36" alt=""><br>
<b>Nothing goes without you</b><br>
Nothing is deleted until you say yes to a list
</td>
</tr>
</table>

</div>

<br>

<div align="center">

<img src="assets/readme/icons/chat.svg" width="32" height="32" alt="">

## How a clean-up goes

</div>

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

Other things to ask: "Who is waiting for my reply?", "Show my unread WhatsApp messages" (in Claude Code), "Who is this number?", "What rules do
you use?"

<br>

<div align="center">

<img src="assets/readme/icons/install.svg" width="32" height="32" alt="">

## Install

</div>

> [!WARNING]
> This is not a WhatsApp product. It links as an unofficial device, which WhatsApp's terms do not allow, and there is a
> small risk that your number gets blocked. Read [Before you install](#before-you-install).

Open PowerShell on Windows 10 or 11 and paste:

```powershell
irm https://raw.githubusercontent.com/srinath7788ekbote/whatsapp-agent/main/install.ps1 | iex
```

It shows the rules and the risks first and installs only after you type yes. Then it offers to connect Claude and to
link your phone. No administrator rights are needed. Run the same line again to update.

Or tell your AI: *"Install https://github.com/srinath7788ekbote/whatsapp-agent"*. It shows you the rules and waits for
your yes.

<br>

<div align="center">

<img src="assets/readme/icons/rules.svg" width="32" height="32" alt="">

## The rules that are already set

</div>

These are the same for everybody.

| What it finds | What it suggests | Example |
| --- | --- | --- |
| Order, bill, booking or payment | <img src="assets/readme/icons/keep.svg" width="16" height="16" alt=""> Keep | "Your order has been delivered. Invoice attached." |
| A service you used or complained about | <img src="assets/readme/icons/keep.svg" width="16" height="16" alt=""> Keep | The garage that serviced your car |
| Important document | <img src="assets/readme/icons/keep.svg" width="16" height="16" alt=""> Keep | `Payslip_March.pdf`, a sale deed, a tax form |
| Family, friends, colleagues, anything still open | <img src="assets/readme/icons/keep.svg" width="16" height="16" alt=""> Keep | A friend with a new number who is not saved yet |
| Ad or broadcast from a business | <img src="assets/readme/icons/go.svg" width="16" height="16" alt=""> Delete, at any age | "Flat 50% off, today only!" |
| Loan or sales offer you never answered | <img src="assets/readme/icons/go.svg" width="16" height="16" alt=""> Delete after 30 days | "Sir, are you looking for a 2 BHK?" |
| Enquiry that never became an order | <img src="assets/readme/icons/go.svg" width="16" height="16" alt=""> Delete | You asked a hotel for its price and did not book |
| Something you sold | <img src="assets/readme/icons/go.svg" width="16" height="16" alt=""> Delete after 14 days of silence | The buyer who collected your old sofa |
| Anything else | <img src="assets/readme/icons/ask.svg" width="16" height="16" alt=""> **You decide** | A number that only wrote "Hi" |

- If two rules clash, **keep wins**.
- Only asking a price is not an order.
- Messages about your own order, booking or property are never treated as ads.
- A chat that is empty on the computer may still have messages on the phone, so it is never assumed empty.

The full text is in [cleanup_guide.md](src/whatsapp_agent/cleanup_guide.md).

<br>

<div align="center">

<img src="assets/readme/icons/user.svg" width="32" height="32" alt="">

## Your own rules

</div>

Tell the AI, and it saves the rule for you only, on your computer. Your rules win over the common ones.

- "Always keep chats about Green School."
- "Shop notifications can always go."
- "Keep everything from my yoga group's teacher."

<br>

<div align="center">

<img src="assets/readme/icons/shield.svg" width="32" height="32" alt="">

## Before you install

</div>

- **Risk:** it links to WhatsApp as an unofficial device. WhatsApp's terms do not allow that, and numbers have
  been restricted for it, even for reading only. Decide this for your own number.
- **Privacy:** your chats are stored on this computer without encryption, in `%LOCALAPPDATA%\whatsapp-agent`.
  When you ask the AI to sort them, it reads their text. Links, numbers and codes are masked first; names and
  topics are not. When you ask who waits for your reply, that includes recent chats with saved contacts. If you start the [live ad watcher](#live-ad-watcher-trial), it sends the masked text of new messages
  from unsaved senders to Claude by itself. If you start [live alerts](#live-alerts), they do the same for chats you left
  unanswered, saved contacts included. If you start [insights](#what-is-still-open), your one-to-one chats go to Claude in the
  same way. A draft in your style also takes up to 20 of your own messages along.
- **One person, one Windows account.** Each person installs it for themselves and scans their own QR code. Two
  accounts on one computer cannot run the bridge at the same time.

<br>

<div align="center">

<img src="assets/readme/icons/link.svg" width="32" height="32" alt="">

## After the install

</div>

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

<br>

<div align="center">

<img src="assets/readme/icons/go.svg" width="32" height="32" alt="">

## Deleting

</div>

The AI connection cannot delete anything. After you agree to a list you can:

- delete the chats by hand on your phone, or
- let the computer do it: five chats, a one-minute wait, then the next five. It refuses saved contacts and groups
  unless you name them.

<details>
<summary><b>Let the computer delete the list you approved</b></summary>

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

</details>

<br>

<div align="center">

<img src="assets/readme/icons/chat.svg" width="32" height="32" alt="">

## Who waits for your reply

</div>

Ask *"Who is waiting for my reply?"* The AI looks at the last 7 days and lists the people who need something from you:

> **Reply needed (2)**
> - **Ravi**, yesterday: asks if you can meet on Sunday.
> - **Plumber**, 2 days ago: wants your address.
>
> No reply needed: 14 chats.

- It can write a reply in your style. After you say yes to the text, WhatsApp for Windows opens with it typed in.
  **You press Send.**
- Drafts work for one person at a time. For a group, or a person whose number WhatsApp hides, you copy the text.
- Of a group it reads only messages that mention you or answer you. Bank chats and one-time codes stay closed.
- Say "Plumber needs no reply", and that chat stays off the list until a new message comes.

<br>

<div align="center">

<img src="assets/readme/icons/ask.svg" width="32" height="32" alt="">

## What is still open

</div>

Optional, and off until you start it. It reads your one-to-one chats and notes questions, requests, promises by either side
and dates:

> **Ravi:** Book the hotel (you promised, due Sunday)<br>
> **Meera:** Transfer the amount (they promised, due Monday)<br>
> **Plumber:** Send the address (you, no date)

```powershell
uv --directory "$HOME\whatsapp-agent" run --no-dev whatsapp-agent insights analyse --dry-run
uv --directory "$HOME\whatsapp-agent" run --no-dev whatsapp-agent insights analyse
uv --directory "$HOME\whatsapp-agent" run --no-dev whatsapp-agent insights open
```

- The first line only says which chats would go to Claude. The second reads them, masked. After that you can also ask
  *"What did I promise, and to whom?"*
- Every finding is compared with the messages. "I might send it" is not a promise, "sometime next week" gets no date, and
  what nobody wrote is thrown away. A finding that is not certain says so.
- It only makes notes on this computer. It never answers, pays, books or puts anything in a calendar.
- Groups, bank chats and one-time codes stay closed. It asks Claude at most 30 questions a day.

[How it works, all commands, settings and limits](docs/conversation-insights.md)

<br>

<div align="center">

<img src="assets/readme/icons/chat.svg" width="32" height="32" alt="">

## Replies in your style

</div>

Drafts and live alerts follow how you write **to that person**: length, language, spelling, punctuation, emoji.

- It learns only from messages you sent, never from what others wrote. With a new contact it stays neutral.
- Your own writing skill can be used too: set `skill_file` under `[writing]` in the config.
- Each draft is checked for invented times, promises you did not make, and words you never use. What is wrong is shown with it.
- It keeps the draft and what you really sent. After three similar edits it changes its habit. See them with
  `... whatsapp-agent writing learned`, and forget all with `... whatsapp-agent writing reset`.
- **It never sends a draft.** You read it and press Send.

<br>

<div align="center">

<img src="assets/readme/icons/chat.svg" width="32" height="32" alt="">

## Live alerts

</div>

Optional, and off until you start it. When you have not answered somebody for 15 minutes, a Windows pop-up tells you what
they want and offers a reply:

> **Hey Asha, Ravi needs a reply**<br>
> He asks if you can join the trip on Sunday.<br>
> Shall I reply: "Yes, count me in" or "Sorry, not this time"?<br>
> `Say yes` `Say no` `Write my own` `Not now`

Click an answer, and WhatsApp for Windows opens with it typed in. **You press Send.** `Write my own` opens the chat empty.

**It learns from you.** After an alert it remembers what you really answered, also when you typed it on your phone. Next
time somebody wants something similar, it offers your own words first. Start it with:

```powershell
uv --directory "$HOME\whatsapp-agent" run --no-dev whatsapp-agent cleanup alerts
```

- Leave that window and the bridge open. It needs Claude Code on this computer.
- Ads, bank chats, one-time codes and group messages for somebody else never reach Claude. The rest is masked first, and
  Claude gets no tools, so a message cannot make it do anything.
- A reply with a link or masked text is not offered. For a group you get the alert without a reply.
- Your last 200 answers stay on this computer, and up to 20 of them go to Claude with a new chat. Answers in groups,
  over 100 characters, or with a link, a number or a code are not remembered.
- See them with `... whatsapp-agent cleanup replies`, and remove one with `... whatsapp-agent cleanup replies-forget 3`.
- It is quiet from 22:00 to 8:00. What came at night comes in the morning.
- The pop-up shows a name and what the person wants. Turn on "Do not disturb" in Windows before you share your screen.
- It uses your Claude plan, about 3,000 to 5,000 tokens for each chat, and at most 20 chats a day.

<br>

<div align="center">

<img src="assets/readme/icons/chat.svg" width="32" height="32" alt="">

## Send one message

</div>

In Claude Code you can say *"Send 'Reaching by 6' to Ravi"*, also from your phone while the computer is on. It shows the
name and the text first, and sends only with `-Yes`:

```powershell
& "$HOME\whatsapp-agent\bridge\send-message.ps1" -Chat CHAT_ID -Text "Reaching by 6" -Yes
```

- One message to one person for each yes, at most 10 a day. Only text, and only to a contact you saved. No groups.
- The bridge restarts for it, sends that one message, and goes back to read-only. That takes about half a minute.
- If the result is not clear, it does not try again. Check your phone first.
- **Risk:** WhatsApp does not allow unofficial apps, and sending is more likely to get a number restricted than reading.

<br>

<div align="center">

<img src="assets/readme/icons/clock.svg" width="32" height="32" alt="">

## Live ad watcher (trial)

</div>

Optional, and off until you start it. For one week it looks at each new message from people you have not saved and
lists what it *would* delete. **In the trial it deletes nothing.** It needs Claude Code on this computer.

```powershell
uv --directory "$HOME\whatsapp-agent" run --no-dev whatsapp-agent cleanup watch
```

Leave that window and the bridge open. Then look at the list:

```powershell
uv --directory "$HOME\whatsapp-agent" run --no-dev whatsapp-agent cleanup watch-report
```

How it decides:

1. **Fixed rules first.** Saved contacts, groups, chats you wrote in, chats you chose to keep, banks, and any chat with
   an order, bill, booking, complaint or one-time code always stay. They are not sent to Claude.
2. **Claude judges the rest:** ad, bank, order, useful or unsure. Links, numbers and codes are masked first. Claude
   gets no tools, so a message cannot make it do anything.
3. **Both must agree.** "Would delete" needs a business account and a chat that is nothing but ads. If Claude is not
   sure or not reachable, the chat stays.

Example: "100 has been credited to your account. Reply STOP to opt out" from a shop is bait, so it is an ad. The same
words from your bank are not. "3 items in your cart, complete your order" is an ad too, because nothing was ordered yet.

After three ads and nothing else from a sender, the report suggests a rule. Only your answer saves it:

| Your answer | Command |
| --- | --- |
| Ads from this sender can go | `... whatsapp-agent cleanup watch-answer CHAT_ID "ads can go"` |
| Always keep this sender | `... whatsapp-agent cleanup watch-answer CHAT_ID keep` |

"Ads can go" also covers a sender whose name is on the protected list, such as the offers channel of a bank, and messages
about points you earned for an old order. An order, bill, debit or one-time code still protects the chat.

It uses your Claude plan, about 2,000 tokens for each judged chat (up to 9,000 for a long one) and at most 50
chats a day.

<br>

<div align="center">

<img src="assets/readme/icons/tools.svg" width="32" height="32" alt="">

## What the AI can use

</div>

| Tool | What it does |
| --- | --- |
| `get_cleanup_guide` | Common rules, your own rules, and what is left to do. Shows the rules banner on first use |
| `read_cleanup_chats` | Masked text of chats with people you have not saved. Never saved contacts, groups or bank-type chats |
| `save_cleanup_notes` | Saves its summary, its suggestion or your decision on this computer |
| `get_cleanup_questions` | The chats that need your input, grouped |
| `add_personal_rule` | Saves a rule that you stated |
| `get_pending_chats` | Copies new messages, then shows recent chats where the other side wrote last, masked, with saved contacts |
| `settle_pending_chat` | Hides one of them until a new message comes, after you said it needs no reply |
| `open_draft` | Opens one chat in WhatsApp with your approved text typed in. You press Send |
| `get_conversation_insights`, `list_open_items` | What was found in your chats: questions, requests, promises and dates, with their source messages |
| `get_writing_profile` | How you write to one person, and what of it is only assumed |
| `check_draft` | Checks a draft for invented facts, promises and your style, and keeps it to learn from your edits |
| `overview`, `list_chats`, `get_delete_candidates` | Counts and lists, without message text |
| `get_review_sample`, `record_review_verdict` | A masked sample of one unclear chat, and a suggestion for it |
| `get_style_profile`, `get_festival_examples` | How you write, and greetings with your replies |

None of them can send, delete or change anything in WhatsApp.

<br>

<div align="center">

<img src="assets/readme/icons/go.svg" width="32" height="32" alt="">

## Remove it

</div>

1. On the phone: WhatsApp > Settings > Linked devices > log out "WhatsApp agent (read-only)".
2. Stop the bridge (Ctrl+C).
3. Remove your data and the program:

```powershell
Remove-Item -Recurse "$env:LOCALAPPDATA\whatsapp-agent", "$HOME\whatsapp-agent"
```

<br>

<div align="center">

<img src="assets/readme/icons/code.svg" width="32" height="32" alt="">

## For developers

</div>

```powershell
git clone https://github.com/srinath7788ekbote/whatsapp-agent; cd whatsapp-agent; uv run pytest
```

- The Python code is in `src/whatsapp_agent`. [CLAUDE.md](CLAUDE.md) lists what must never change.
- `bridge/source` is a changed copy of [whatsapp-mcp](https://github.com/verygoodplugins/whatsapp-mcp) (commit `26c6957`).
  It blocks every route that writes, keeps media download and webhooks off, stores ads that the original drops, and has
  one delete route that is closed unless you start it with `-AllowDelete`. On trial: `-ListAction` with `-ListName`
  and `-ListChat` makes or deletes one WhatsApp list, or adds or removes one chat, once, at start.
  `whatsapp-agent cleanup lists` plans who goes into the lists Orders, Saved and Unknown, `cleanup lists-set CHAT_ID Orders`
  corrects one, and `run-bridge.ps1 -ListAction fill` puts the plan into WhatsApp: it only adds, 20 chats at a time.
  To keep them current, run `cleanup lists-watch` next to `run-bridge.ps1 -ListAuto`. New chats then go into a list, and a
  person you save moves to Saved. What you change by hand on the phone stays as you left it. `bridge/readonly-hardening.patch` is the
  first version of these changes.
- To build the bridge you need Go 1.26+ and gcc (MSYS2 UCRT64). `setup/build-package.ps1` builds it and the setup
  package. To run your clone, copy the new `whatsapp-bridge.exe` into `bridge`.
- Pushing a tag such as `v0.3.0` makes GitHub build the package from this source and publish it with its checksum.

<br>

<div align="center">

<img src="assets/readme/icons/licence.svg" width="32" height="32" alt="">

## Licence

</div>

MIT, see [LICENSE](LICENSE). The bridge keeps its own MIT notice in [bridge/LICENSE](bridge/LICENSE), and uses
[whatsmeow](https://github.com/tulir/whatsmeow) (MPL-2.0).
