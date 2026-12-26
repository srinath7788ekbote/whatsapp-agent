"""The checker: a claim of the AI counts only as far as the messages support it.

All conversations here are invented.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from pydantic import ValidationError

from whatsapp_agent.insight_check import Msg, check
from whatsapp_agent.insight_dates import zone
from whatsapp_agent.insight_models import Found, FoundItem, Item, answer_schema

START = datetime(2026, 12, 26, 10, 30, tzinfo=zone("Asia/Kolkata"))  # a Saturday
SUNDAY = date(2026, 12, 27)


def talk(*lines, start=START):
    """("contact", "Hi") or ("me", "Hi", {more fields of Msg}), one minute apart."""
    return [
        Msg(
            **{
                "ref": f"m{n}",
                "id": f"ID{n}",
                "jid": "x@s.whatsapp.net",
                "from_me": who == "me",
                "sent": start + timedelta(minutes=n),
                "text": text,
                "shown": text,
            }
            | (more[0] if more else {})
        )
        for n, (who, text, *more) in enumerate(lines, 1)
    ]


def claim(kind, sources, quote, **more):
    """One item as the AI would answer it. The defaults are an open thing that I have to do."""
    return {
        "known": None,
        "type": kind,
        "description": "Do the thing",
        "owner": "me",
        "sources": sources.split(),
        "quote": quote,
        "response": "required",
        "status": "pending",
        "settled_by": [],
        "due": None,
        "priority": "normal",
        "confidence": 0.9,
    } | more


def due(text, message, day=None):
    return {"text": text, "message": message, "date": day}


def look(messages, *claims, summary="We talk.", known=None, withdrawn=(), new=None):
    found = Found.model_validate(
        {"summary": summary, "items": list(claims), "withdrawn": list(withdrawn)}
    )
    return check(found, messages, known, "Meera", new)


def only(checked):
    ((_, item),) = checked.items
    return item


# ------------------------------------------------------------------ questions and answers


def test_01_a_direct_question_needs_an_answer():
    m = talk(("contact", "Are we still meeting tomorrow?"))
    ask = claim("question", "m1", "still meeting tomorrow", description="Is the meeting still on")
    checked = look(m, ask)
    item = only(checked)
    assert (item.type, item.response, item.status) == ("question", "required", "pending")
    assert item.source_message_ids == ["ID1"] and checked.status == "valid"


def test_02_an_answered_question_is_not_open():
    m = talk(("contact", "Are you coming?"), ("me", "Yes, on my way"))
    item = only(look(m, claim("question", "m1", "coming", response="answered", settled_by=["m2"])))
    assert (item.response, item.status) == ("answered", "done")
    assert item.settled_by_message_ids == ["ID2"]


def test_an_answer_that_nobody_wrote_opens_the_question_again():
    m = talk(("contact", "Did you receive the payment?"))
    item = only(look(m, claim("question", "m1", "receive the payment", response="answered")))
    assert item.response == "required" and "no_answer_found" in item.notes


def test_let_me_check_is_not_an_answer_yet():
    m = talk(("contact", "Did you receive the payment?"), ("me", "Let me check"))
    item = only(look(m, claim("question", "m1", "payment", response="answered", settled_by=["m2"])))
    assert item.response == "recommended" and item.status == "pending"


def test_a_question_is_answered_when_i_quoted_it():
    m = talk(("contact", "Which floor?"), ("me", "Third", {"quoted_id": "ID1"}))
    item = only(look(m, claim("question", "m1", "Which floor")))
    assert item.response == "answered" and item.status == "done"


def test_open_although_i_wrote_later_is_only_not_sure():
    m = talk(("contact", "Which floor?"), ("me", "Nice weather there"))
    item = only(look(m, claim("question", "m1", "Which floor")))
    assert item.response == "uncertain" and "you_wrote_later" in item.notes


def test_09_a_rhetorical_question_is_not_a_task():
    m = talk(("contact", "Why does this always happen 😂"))
    item = only(look(m, claim("question", "m1", "always happen")))
    assert item.type == "rhetorical_question" and item.response == "uncertain"


def test_10_thanks_needs_no_reply_even_if_the_ai_says_urgent():
    m = talk(("contact", "Thanks!"))
    assert look(m, claim("question", "m1", "Thanks", priority="high")).items == []
    item = only(look(m, claim("information", "m1", "Thanks", priority="high")))
    assert item.response == "not_required" and item.priority == "normal"
    assert item.validation == "flagged"


@pytest.mark.parametrize(
    "text", ["Thanks for helping me!", "Ok bro", "Thank you so much 🙏", "Good night", "Okayy cool"]
)
def test_other_closing_messages(text):
    item = only(look(talk(("contact", text)), claim("request", "m1", text)))
    assert item.response == "not_required"


def test_a_question_at_the_end_that_the_ai_missed_is_kept():
    m = talk(("me", "Hi"), ("contact", "Can you share the address?"))
    item = only(look(m))
    assert item.source_message_ids == ["ID2"]
    assert (item.response, item.notes) == ("uncertain", ["found_by_rule"])
    assert look(m, new=set()).items == []  # it was read before


# ------------------------------------------------------------------ requests


def test_03_a_request_without_a_deadline_gets_none():
    m = talk(("contact", "Please call me when you're free."))
    item = only(look(m, claim("request", "m1", "call me", response="recommended")))
    assert item.deadline is None and item.status == "pending"


def test_04_a_request_with_a_deadline():
    m = talk(("contact", "Can you send me the report by Friday?"))
    item = only(look(m, claim("request", "m1", "send me the report", due=due("by Friday", "m1"))))
    assert item.deadline.normalized_date == date(2027, 1, 1)
    assert item.deadline.original_text == "by Friday" and item.deadline.time is None
    assert item.deadline.source_message_id == "ID1"
    assert (item.response, item.status) == ("required", "pending")


def test_11_several_requests_in_one_message():
    m = talk(("contact", "Please send the bill and call the plumber"))
    checked = look(
        m,
        claim("request", "m1", "send the bill", description="Send the bill"),
        claim("request", "m1", "call the plumber", description="Call the plumber"),
    )
    assert [i.description for _, i in checked.items] == ["Send the bill", "Call the plumber"]


FILE = (("contact", "Can you send the file?"), ("me", "Sure, sending it now."), ("me", "Sent."))


def test_12_a_request_that_was_finished_is_closed_even_if_the_ai_says_open():
    item = only(look(talk(*FILE), claim("request", "m1", "send the file")))
    assert (item.status, item.response) == ("done", "answered")
    assert item.settled_by_message_ids == ["ID3"]


def test_sending_it_now_is_not_done():
    m = talk(*FILE[:2])
    wrong = claim("request", "m1", "send the file", status="done", settled_by=["m2"])
    item = only(look(m, wrong))
    assert item.status == "pending" and "only_promised_not_done" in item.notes


@pytest.mark.parametrize("text", ["Not sent yet", "Will be done by 5", "Sent?", "Booked a cab"])
def test_words_that_do_not_finish_the_request(text):
    m = talk(FILE[0], ("me", text))
    assert only(look(m, claim("request", "m1", "send the file"))).status == "pending"


def test_done_without_proof_is_not_believed():
    item = only(look(talk(FILE[0]), claim("request", "m1", "send the file", status="done")))
    assert item.status == "uncertain"


def test_a_bare_done_after_two_requests_does_not_say_which():
    m = talk(("contact", "Pay the rent"), ("contact", "Water the plants"), ("me", "Done"))
    checked = look(
        m,
        claim("request", "m1", "Pay the rent", description="Pay the rent"),
        claim("request", "m2", "Water the plants", description="Water the plants"),
    )
    assert {i.status for _, i in checked.items} == {"uncertain"}


def test_a_request_to_me_cannot_come_from_me():
    checked = look(talk(("me", "Please send the file")), claim("request", "m1", "send the file"))
    assert checked.items == [] and checked.errors == ["item 1: wrong_owner"]


def test_what_the_contact_has_to_do_waits_for_them():
    m = talk(("me", "Please send the file"))
    assert only(look(m, claim("request", "m1", "send", owner="contact"))).response == "waiting"


# ------------------------------------------------------------------ promises


def test_05_my_promise():
    m = talk(("me", "Sure, I’ll send you the document tomorrow."))
    promise = claim("commitment", "m1", "send you the document", due=due("tomorrow", "m1"))
    item = only(look(m, promise))
    assert (item.type, item.owner, item.status) == ("commitment", "me", "pending")
    assert item.deadline.normalized_date == SUNDAY and item.response == "not_required"


def test_06_their_promise():
    m = talk(("contact", "I'll transfer the amount by Monday."))
    promise = claim("commitment", "m1", "transfer the amount", owner="contact")
    item = only(look(m, promise | {"due": due("by Monday", "m1", "2026-12-28")}))
    assert (item.type, item.response) == ("commitment", "waiting")
    assert item.deadline.normalized_date == date(2026, 12, 28) and item.notes == []


@pytest.mark.parametrize(
    "text",
    [
        "I might send the report tomorrow.",
        "Maybe I'll send the report tomorrow",
        "I'll try to send the report",
        "Hopefully I will send the report",
        "Shall I send the report?",
        "Shayad send the report kar dunga",
    ],
)
def test_07_a_maybe_is_never_a_promise(text):
    """The AI even leaves the "might" out of its quote."""
    item = only(look(talk(("me", text)), claim("commitment", "m1", "send the report")))
    assert item.type == "tentative" and item.confidence <= 0.6
    assert item.notes == ["only_tentative"]


def test_a_maybe_in_the_other_half_does_not_weaken_a_promise():
    m = talk(("me", "I might be late, but I'll send the report tonight"))
    assert only(look(m, claim("commitment", "m1", "send the report"))).type == "commitment"


@pytest.mark.parametrize("yes", ["Yes", "Sure bro", "Okayy will do", "Haan", "Ok done"])
def test_yes_to_a_request_is_a_promise(yes):
    m = talk(("contact", "Can you finalise it by Sunday?"), ("me", yes))
    promise = claim("commitment", "m1 m2", yes, due=due("by Sunday", "m1"))
    item = only(look(m, promise))
    assert item.type == "commitment" and item.deadline.normalized_date == SUNDAY


@pytest.mark.parametrize(
    ("who", "text", "code"),
    [
        ("me", "How was your trip", "no_promise_in_words"),
        ("me", "Okay thanks", "no_promise_in_words"),
        ("me", "I can't send the report", "refused_not_promised"),
        ("contact", "I'll send the report", "wrong_owner"),
    ],
)
def test_17_an_unsupported_promise_is_thrown_away(who, text, code):
    checked = look(talk((who, text)), claim("commitment", "m1", text))
    assert checked.items == [] and checked.errors == [f"item 1: {code}"]


def test_a_promise_in_a_language_the_rules_do_not_know_stays_a_maybe():
    m = talk(("me", "ನಾಳೆ ಕಳಿಸ್ತೀನಿ"))
    item = only(look(m, claim("commitment", "m1", "ನಾಳೆ ಕಳಿಸ್ತೀನಿ")))
    assert item.type == "tentative" and "language_not_checked" in item.notes


def test_hinglish():
    m = talk(("contact", "Kab aaoge?"), ("me", "Kal bhej dunga bhai"))
    checked = look(
        m,
        claim("question", "m1", "Kab aaoge", description="When will I come", response="uncertain"),
        claim("commitment", "m2", "bhej dunga", due=due("Kal", "m2", "2026-12-27")),
    )
    promise = checked.items[1][1]
    assert promise.type == "commitment"
    assert promise.deadline.normalized_date is None and promise.deadline.is_ambiguous


# ------------------------------------------------------------------ dates


def test_08_a_vague_date_stays_open():
    m = talk(("contact", "Let’s catch up sometime next week."))
    item = only(look(m, claim("event", "m1", "catch up", due=due("sometime next week", "m1"))))
    assert item.deadline.is_ambiguous and item.deadline.normalized_date is None
    assert item.deadline.original_text == "sometime next week"


def test_16_an_invented_date_is_removed():
    m = talk(("contact", "Let's catch up sometime next week."))
    vague = claim("event", "m1", "catch up", due=due("sometime next week", "m1", "2026-12-28"))
    item = only(look(m, vague))
    assert item.deadline.normalized_date is None and "invented_date_dropped" in item.notes
    item = only(look(m, vague | {"due": due("28 December", "m1", "2026-12-28")}))
    assert item.deadline is None and "date_not_in_message" in item.notes
    checked = look(m, vague | {"description": "Meeting on 28 December"})
    assert checked.items == [] and checked.errors[0] == "item 1: invented_number"


def test_a_wrong_date_is_corrected():
    m = talk(("contact", "Send me the file tomorrow"))
    item = only(look(m, claim("request", "m1", "file", due=due("tomorrow", "m1", "2026-12-28"))))
    assert item.deadline.normalized_date == SUNDAY and "date_corrected" in item.notes


def test_a_year_that_was_masked_for_the_ai_is_read_here():
    m = talk(("contact", "Rent is due 5 January 2027", {"shown": "Rent is due 5 January [code]"}))
    item = only(look(m, claim("event", "m1", "Rent is due", due=due("5 January [code]", "m1"))))
    assert item.deadline.normalized_date == date(2027, 1, 5)


def test_18_the_day_is_counted_from_the_message_and_not_from_now():
    late = datetime(2026, 12, 31, 23, 50, tzinfo=zone("Asia/Kolkata"))
    m = talk(("contact", "Call me tomorrow at 7 pm"), start=late)
    item = only(look(m, claim("request", "m1", "Call me", due=due("tomorrow at 7 pm", "m1"))))
    assert item.deadline.normalized_date == date(2027, 1, 1)
    assert item.deadline.timestamp.isoformat() == "2027-01-01T19:00:00+05:30"
    assert item.deadline.timezone == "Asia/Kolkata"


# ------------------------------------------------------------------ doubt, invention, shape


def test_14_conflicting_messages_stay_uncertain():
    m = talk(("contact", "Come at 5"), ("contact", "No wait, 6. Or maybe not at all"))
    unsure = claim("request", "m1 m2", "Come at 5", response="uncertain", status="uncertain")
    item = only(look(m, unsure))
    assert (item.response, item.status) == ("uncertain", "uncertain")


def test_every_claim_needs_a_real_message_and_real_words():
    m = talk(("contact", "Can you send the file?"))
    checked = look(m, claim("request", "m9", "send"), claim("request", "m1", "send the money"))
    assert checked.errors == ["item 1: unknown_message", "item 2: quote_not_found"]


def test_an_invented_number_or_day_in_the_summary_keeps_the_old_one():
    m = talk(("contact", "Can you send the file?"))
    for text in ("Meera wants 500 rupees.", "Meera wants the file by Tuesday."):
        checked = look(m, claim("request", "m1", "send the file"), summary=text)
        assert checked.summary is None and checked.status == "flagged"


def test_urgent_needs_urgent_words():
    m = talk(("contact", "Send the file"), ("contact", "Call me asap"))
    checked = look(
        m,
        claim("request", "m1", "Send the file", priority="high"),
        claim("request", "m2", "Call me", priority="high"),
    )
    assert [i.priority for _, i in checked.items] == ["normal", "high"]


def test_errors_never_hold_message_text():
    m = talk(("contact", "My secret plan"))
    checked = look(m, claim("request", "m1", "another secret"), summary="Plan for 9999.")
    assert "secret" not in str(checked.errors) and "9999" not in str(checked.errors)


@pytest.mark.parametrize(
    "wrong",
    [
        {"type": "order"},
        {"status": "open"},
        {"owner": "somebody"},
        {"confidence": 1.2},
        {"confidence": -0.1},
        {"sources": []},
        {"description": None},
        {"surprise": 1},
    ],
)
def test_the_shape_of_an_item_is_strict(wrong):
    with pytest.raises(ValidationError):
        FoundItem.model_validate(claim("request", "m1", "x") | wrong)


def test_the_schema_for_the_ai_has_no_references():
    assert "$ref" not in str(answer_schema(Found))


# ------------------------------------------------------------------ open items from earlier


def saved(**more):
    return Item(
        **{
            "id": "abc",
            "type": "request",
            "description": "Send the file",
            "owner": "me",
            "response": "required",
            "status": "pending",
            "priority": "normal",
            "confidence": 0.9,
            "source_message_ids": ["OLD1"],
        }
        | more
    )


def test_an_old_request_is_closed_by_a_new_message_even_if_the_ai_forgets_it():
    ((one, item),) = look(talk(("me", "Sent")), known={"k1": saved()}).items
    assert one == "abc" and (item.status, item.response) == ("done", "answered")


def test_an_update_cannot_change_who_or_what_or_make_a_maybe_a_promise():
    known = {"k1": saved(type="tentative")}
    m = talk(("contact", "Hi"))
    base = claim("commitment", "", "", known="k1")
    assert look(m, base | {"owner": "contact"}, known=known).errors == ["item 1: changed_item"]
    assert look(m, base | {"known": "k7"}, known=known).errors == ["item 1: unknown_item"]
    assert only(look(m, base, known=known)).type == "tentative"
