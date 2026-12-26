# Conversation insights and writing style

What `whatsapp-agent insights` and `whatsapp-agent writing` do, how a claim of the AI is checked, and what they cannot do.
Both only read and make notes on this computer. They never send, delete, pay, book or change a contact, and they act on
nothing they find.

## From a message to a saved item

```text
bridge files (read-only) -> local copy -> new messages of one person
  -> masked, with a few older messages, the open items and the last summary
  -> AI (no tools) -> JSON
  -> 1. shape check      insight_models.py    wrong shape: thrown away, nothing saved
  -> 2. message check    insight_check.py     no support: dropped, or made weaker
  -> 3. merge            insights.py          same thing again: updated, not listed twice
  -> own tables in the local database, with links to the source messages
```

| File | What it does |
| --- | --- |
| `insights.py` | Picks conversations and messages, merges, saves, lists. The commands |
| `insight_prompt.md` | The instructions for the AI |
| `insight_provider.py` | Where answers come from: Claude Code, or `mock`. A new provider goes here |
| `insight_models.py` | The JSON shapes, as Pydantic models |
| `insight_check.py` | Compares each claim with the messages, with fixed rules |
| `insight_dates.py` | Works out a day from words such as "by Friday" |
| `writing.py`, `writing_prompt.md` | Style for each person, drafts, their check, and learning from edits |

### What the message check does

| The AI says | The check |
| --- | --- |
| Anything | Must name real messages and quote words that stand in one of them |
| A promise | The words must promise something, or say yes to a request. "I might" becomes `tentative` |
| Who has to act | A request to me must come from the other person, and my promise from me |
| A date | The words must stand in the message. The day is worked out again here, from the time that message was sent. "Next week" and "kal" stay without a day |
| Answered or done | Needs a later message that answers or finishes it. "Sending it now" is not done |
| "Thanks!" is urgent | No reply needed, normal priority |
| A number in a text | Must stand in the messages |

A dropped or changed claim leaves a short code, such as `invented_date_dropped`. Codes hold no message text. An item with a
code is `flagged`: it is shown, but it is not certain. If nothing in an answer has support, the answer is `rejected`.

### New messages only

Each conversation remembers its last analysed message. The next look sends at most 40 new messages with 12 older ones.
Without a new message there is no question to the AI. An edited or revoked message among the latest ones is read again.
After three useless answers for the same messages it waits for a new message.

## Example

All names and messages are invented. What the AI gets:

```json
{
  "contact": "Meera",
  "previous_summary": "",
  "open_items": [],
  "messages": [
    {
      "id": "m1",
      "from": "contact",
      "sent": "Sat 2026-12-26 10:30",
      "text": "Hey, have you booked the hotel for our trip?",
      "new": true
    },
    {
      "id": "m2",
      "from": "me",
      "sent": "Sat 2026-12-26 10:31",
      "text": "Not yet. I'm checking a few options.",
      "new": true
    },
    {
      "id": "m3",
      "from": "contact",
      "sent": "Sat 2026-12-26 10:32",
      "text": "Can you finalise it by Sunday?",
      "new": true
    },
    {
      "id": "m4",
      "from": "me",
      "sent": "Sat 2026-12-26 10:33",
      "text": "Yes, I'll book it by Sunday.",
      "new": true
    }
  ]
}
```

What it answers:

```json
{
  "summary": "Meera asked whether the hotel for our trip is booked. It is not booked yet. I promised to book it by Sunday.",
  "items": [
    {
      "known": null,
      "type": "commitment",
      "description": "Book the hotel for the trip",
      "owner": "me",
      "sources": [
        "m3",
        "m4"
      ],
      "quote": "I'll book it by Sunday",
      "response": "not_required",
      "status": "pending",
      "settled_by": [],
      "due": {
        "text": "by Sunday",
        "message": "m4",
        "date": "2026-12-27"
      },
      "priority": "high",
      "confidence": 0.95
    }
  ],
  "withdrawn": []
}
```

What is kept and shown after the check:

```json
{
  "conversation_id": "dd723152",
  "contact": {
    "name": "Meera",
    "identifier": "a8117cac"
  },
  "summary": {
    "text": "Meera asked whether the hotel for our trip is booked. It is not booked yet. I promised to book it by Sunday.",
    "updated_at": "2026-12-26T10:40:00+05:30"
  },
  "reply_status": "no_reply_required",
  "intents": [],
  "commitments": [
    {
      "id": "c260843c4ea2",
      "type": "commitment",
      "description": "Book the hotel for the trip",
      "owner": "me",
      "response": "not_required",
      "status": "pending",
      "priority": "high",
      "confidence": 0.95,
      "deadline": {
        "original_text": "by Sunday",
        "normalized_date": "2026-12-27",
        "time": null,
        "timestamp": null,
        "timezone": "Asia/Kolkata",
        "is_ambiguous": false,
        "source_message_id": "3"
      },
      "source_message_ids": [
        "2",
        "3"
      ],
      "settled_by_message_ids": [],
      "validation": "valid",
      "notes": [],
      "overdue": false
    }
  ],
  "pending_responses": [],
  "important_dates": [
    {
      "id": "c260843c4ea2",
      "type": "commitment",
      "description": "Book the hotel for the trip",
      "owner": "me",
      "response": "not_required",
      "status": "pending",
      "priority": "high",
      "confidence": 0.95,
      "deadline": {
        "original_text": "by Sunday",
        "normalized_date": "2026-12-27",
        "time": null,
        "timestamp": null,
        "timezone": "Asia/Kolkata",
        "is_ambiguous": false,
        "source_message_id": "3"
      },
      "source_message_ids": [
        "2",
        "3"
      ],
      "settled_by_message_ids": [],
      "validation": "valid",
      "notes": [],
      "overdue": false
    }
  ],
  "priority": "high",
  "needs_attention": true,
  "validation": {
    "status": "valid",
    "errors": []
  },
  "analysis_metadata": {
    "model": "mock",
    "analysed_at": "2026-12-26T10:40:00+05:30",
    "schema_version": "1.0"
  }
}
```

## Commands

Put `uv --directory "$HOME\whatsapp-agent" run --no-dev whatsapp-agent` in front of each.

| Command | What it does |
| --- | --- |
| `insights analyse --dry-run` | Says which conversations would go to the AI. Sends nothing |
| `insights analyse --days 7 --limit 10` | Looks at new messages now. `--chat ID` for one person, `--again` to read it again |
| `insights watch` | Looks at new messages as they come, until you press Ctrl+C |
| `insights open --kind commitments` | What is open. Kinds: all, responses, requests, commitments, deadlines |
| `insights show ID` | Everything about one person, as JSON |
| `insights settle ITEM done` | Says that an item is finished, or `cancelled`. It does not come back |
| `insights status` | How much was analysed, and how many answers were thrown away |
| `insights forget --chat ID` or `--all` | Removes what was found. The messages stay |
| `writing show ID` | How you write to this person, and where that comes from |
| `writing suggest ID` | Drafts replies and checks them. Sends nothing |
| `writing check ID "text"` | Checks your own draft |
| `writing relationship ID friends` | Says what kind of person this is: family, friends, work, managers, leadership |
| `writing prefer "text"` | Saves a wish about your style, with `--chat ID` for one person |
| `writing learned` | What your edits show. `writing ignore KEY` switches one off, `writing reset` forgets all |

An AI app gets the same through the MCP tools `get_conversation_insights`, `list_open_items`, `get_writing_profile` and
`check_draft`.

## Settings

In `%LOCALAPPDATA%\whatsapp-agent\config.toml`. An environment variable wins over the file.

| Setting | Variable | Default |
| --- | --- | --- |
| `[insights] provider` | `WHATSAPP_AGENT_PROVIDER` | `claude-code` |
| `[insights] model` | `WHATSAPP_AGENT_MODEL` | `sonnet` |
| `[insights] timezone` | `WHATSAPP_AGENT_TIMEZONE` | `Asia/Kolkata` |
| `[insights] daily_limit` | `WHATSAPP_AGENT_DAILY_LIMIT` | `30` questions |
| `[insights] verify` | `WHATSAPP_AGENT_VERIFY` | `false`. `true` asks a second time about flagged items |
| `[writing] skill_file` | `WHATSAPP_AGENT_STYLE_SKILL` | none |
| `[writing] skill_section` | | `WhatsApp` |
| `[relationships]` | | names or numbers for each kind of person |

`claude-code` uses Claude Code on this computer with your own plan. A Claude plan does not include access to the Claude
API, so no API key is needed or used. For the API or a model on your computer, add a class with `name` and `ask` to
`insight_provider.py` and list it in `PROVIDERS`.

`WHATSAPP_AGENT_LOG=WARNING` makes the log quieter. The log holds ids and codes, never names or message text.

## Writing style

For each person, the first of these that has an answer wins:

1. **Stated by you:** `writing prefer`, or lines in `writing-style.txt` next to the database.
2. **Learned from your edits.**
3. **Your writing skill:** only its `## WhatsApp` part. If it cannot be loaded, every result says so.
4. **Observed:** your own messages to this person, from five on. With fewer, your messages to this kind of person.
5. **Assumed:** neutral, if nothing is known. Always listed as an assumption.

Other people's messages never shape the style. A draft is checked for invented numbers and days, promises, a "yes" to a
request, things only you can know, length, formality, words, punctuation, emoji and language. `look_closely` means: read this
one before you use it. Every draft waits for you in any case.

**Learning.** The draft and what you really sent are kept side by side, for three days of waiting at most. A habit counts
only after three edits, and only if you made the change in at least 60% of the drafts where you could have. An answer
that is quite different from the draft teaches nothing.

## Limits

- One-to-one chats only. Groups, archived chats, banks and other protected chats are left out.
- Voice notes, photos and calls are not understood. The AI only sees that there was one.
- The wording rules know English and Hindi in Latin letters. A promise in another language stays `tentative`.
- "Kal" can mean yesterday or tomorrow, so it never gets a date.
- The first look at a person starts with their latest 40 messages, not with the whole history.
- A summary is checked for invented numbers and days only. Other mistakes in it are possible.
- Fixed rules cannot catch every wrong reading. Look at the source messages before something important.
- Masked text still holds names and topics, and it goes to the AI provider.
- Windows has no list of time zones for Python. `Asia/Kolkata` works without it. Another zone needs the `tzdata` package,
  and without it the command stops and says so.

## Tests

```powershell
uv run pytest tests/test_insight_dates.py tests/test_insight_check.py tests/test_insights.py tests/test_writing.py
```

They use invented chats and the mock provider, so they need no AI and no phone.
