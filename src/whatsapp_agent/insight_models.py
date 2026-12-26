"""The shapes of conversation insights: what the AI may answer, and what is kept and shown.

The AI answers with `Found`. It is only a claim. `insight_check` compares it with the messages, and
what survives becomes `Item` and `ConversationInsight`.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "1.0"

ItemType = Literal[
    "question",
    "rhetorical_question",
    "request",
    "commitment",
    "tentative",  # "I might send it": never a commitment
    "event",
    "information",
]
Owner = Literal["me", "contact", "unclear"]  # who has to act or answer
Response = Literal["required", "recommended", "not_required", "answered", "waiting", "uncertain"]
Status = Literal["pending", "done", "cancelled", "uncertain"]
Priority = Literal["high", "normal", "low"]
ReplyStatus = Literal[
    "reply_required",
    "reply_recommended",
    "no_reply_required",
    "already_answered",
    "waiting_for_contact",
    "uncertain",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ what the AI answers


class FoundDate(Strict):
    """A date the AI saw. `text` must be the exact words; the real date is worked out here."""

    text: str = Field(min_length=1, max_length=80)
    message: str
    date: str | None = Field(description="YYYY-MM-DD, or null if the words do not name one day")


class FoundItem(Strict):
    known: str | None = Field(description="the k-number of an open item this updates, else null")
    type: ItemType
    description: str = Field(min_length=3, max_length=200)
    owner: Owner
    sources: list[str] = Field(max_length=10)
    quote: str = Field(max_length=300)
    response: Response
    status: Status
    settled_by: list[str] = Field(max_length=10)
    due: FoundDate | None
    priority: Priority
    confidence: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def has_a_source(self) -> FoundItem:
        if not self.sources and not self.known:
            raise ValueError("an item needs a source message")
        return self


class Found(Strict):
    summary: str = Field(min_length=1, max_length=900)
    items: list[FoundItem] = Field(max_length=30)
    withdrawn: list[str] = Field(
        max_length=30, description="k-numbers of open items that were a misunderstanding"
    )


class Verdict(Strict):
    item: int
    supported: Literal["yes", "no", "unsure"]


class Verdicts(Strict):
    """The answer of the optional second look."""

    verdicts: list[Verdict] = Field(max_length=30)


def answer_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The JSON schema of a model with every reference written out, for providers that need that."""
    schema = model.model_json_schema()
    parts = schema.pop("$defs", {})

    def fill(node: Any) -> Any:
        if isinstance(node, dict):
            if ref := node.get("$ref"):
                return fill(parts[ref.rsplit("/", 1)[1]])
            return {k: fill(v) for k, v in node.items() if k != "title" or not isinstance(v, str)}
        return [fill(v) for v in node] if isinstance(node, list) else node

    return fill(schema)


# ------------------------------------------------------------------ what is kept and shown


class Deadline(Strict):
    original_text: str
    normalized_date: date | None
    time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    timestamp: AwareDatetime | None = None
    timezone: str
    is_ambiguous: bool
    source_message_id: str


class Item(Strict):
    id: str = ""
    type: ItemType
    description: str
    owner: Owner
    response: Response
    status: Status
    priority: Priority
    confidence: float = Field(ge=0, le=1)
    deadline: Deadline | None = None
    source_message_ids: list[str] = Field(min_length=1)
    settled_by_message_ids: list[str] = []
    validation: Literal["valid", "flagged"] = "valid"
    notes: list[str] = []
    overdue: bool = False


class Contact(Strict):
    name: str
    identifier: str


class Summary(Strict):
    text: str
    updated_at: AwareDatetime


class Validation(Strict):
    status: Literal["valid", "flagged", "rejected"]
    errors: list[str]


class Metadata(Strict):
    model: str
    analysed_at: AwareDatetime
    schema_version: str = SCHEMA_VERSION


class ConversationInsight(Strict):
    conversation_id: str
    contact: Contact
    summary: Summary
    reply_status: ReplyStatus
    intents: list[Item]
    commitments: list[Item]
    pending_responses: list[Item]
    important_dates: list[Item]
    priority: Priority
    needs_attention: bool
    validation: Validation
    analysis_metadata: Metadata
