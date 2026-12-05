"""The typed objects that flow between LifeCall's components.

Adapted from AgentHire's `backend/models.py` (see README, "What came from earlier
work"). The conversation engine (`voice/engine/`) depends only on the types in the
first part of this file. The LifeCall data model (build/LLD.md, section 4) is added
to this file as each part is built.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class Language(StrEnum):
    TELUGU = "te"
    HINDI = "hi"
    ENGLISH = "en"


class Outcome(StrEnum):
    """How a call ended. Each call type uses only its own set (`outcome_meanings`)."""

    AVAILABLE = "available"
    NOT_AVAILABLE = "not_available"
    CALL_BACK_LATER = "call_back_later"
    WRONG_NUMBER = "wrong_number"
    DECLINED = "declined"
    NO_ANSWER = "no_answer"
    HOLD_CONFIRMED = "hold_confirmed"
    HOLD_REFUSED = "hold_refused"
    # Set only by the verifier, when the transcript does not back the outcome the
    # model chose. Never offered to the live agent (not in any outcome_meanings).
    UNCLEAR = "unclear"


AVAILABILITY_KIND = "blood_bank_availability"
HOLD_KIND = "hold_request"

_NO_ANSWER = ("no person answered: the phone was not picked up, or only voicemail or a recorded message "
              "answered")
_DECLINED = ("they refused to talk at all, refused to say whether it is available, or asked not to be "
             "called again")
# Tease test (4 Dec): "chicken biryani undi" (a joke) was set as a wrong number. Like LiveKit's
# EndCallTool ("do not call when intent is unclear"), an odd answer is not enough.
_WRONG_NUMBER = ("they said this is not a blood bank or blood centre, or not the place that was meant to be "
                 "called (an odd or joking answer is not enough: ask first)")
_CALL_BACK = ("they could not answer now and asked to be called back later, or asked you to call another "
              "number or department")

# What each outcome means, shared by the live agent's tools and the post-call
# verifier, so both judge a call by the same definitions.
AVAILABILITY_OUTCOME_MEANINGS = {
    Outcome.NO_ANSWER: _NO_ANSWER,
    # Hindi test call (4 Dec): "yes, it is there" and then "the count is confidential" was set
    # as not available. Refusing a detail does not undo what they already said.
    Outcome.AVAILABLE: ("they have the requested blood group and component available right now, even if "
                        "they would not say how many units or share other details, or set a condition"),
    # Call f76b (5 Dec): "we give only to our own patients" was set as not available.
    Outcome.NOT_AVAILABLE: ("they said they do not have the requested blood group and component available "
                            "right now (not when they only refused to share details or set a condition)"),
    Outcome.CALL_BACK_LATER: _CALL_BACK,
    Outcome.WRONG_NUMBER: _WRONG_NUMBER,
    Outcome.DECLINED: _DECLINED,
}

HOLD_OUTCOME_MEANINGS = {
    Outcome.NO_ANSWER: _NO_ANSWER,
    Outcome.HOLD_CONFIRMED: "they agreed to keep the units aside for this patient",
    Outcome.HOLD_REFUSED: "they will not keep the units aside, or no longer have them",
    Outcome.CALL_BACK_LATER: _CALL_BACK,
    Outcome.WRONG_NUMBER: _WRONG_NUMBER,
    Outcome.DECLINED: _DECLINED,
}

# Outcomes that mean the other side is taking part, so every required fact must be asked.
TAKING_PART = (Outcome.AVAILABLE, Outcome.HOLD_CONFIRMED)
# Outcomes that settle a conversation with nothing more to find.
SETTLED = (Outcome.NOT_AVAILABLE, Outcome.HOLD_REFUSED, Outcome.CALL_BACK_LATER, Outcome.WRONG_NUMBER,
           Outcome.DECLINED, Outcome.NO_ANSWER)


def outcome_meanings(kind: str) -> dict[Outcome, str]:
    """The outcomes a call type may end with, and what each means."""
    return HOLD_OUTCOME_MEANINGS if kind == HOLD_KIND else AVAILABILITY_OUTCOME_MEANINGS


class EventType(StrEnum):
    """Entries the conversation engine reports. The back end maps them onto the
    console's event stream (build/HLD.md, section 7)."""

    CONVERSATION_STARTED = "conversation_started"
    AGENT_SAID = "agent_said"
    PERSON_SAID = "person_said"
    TOOL_CALLED = "tool_called"
    FACT_RECORDED = "fact_recorded"
    OUTCOME_SET = "outcome_set"
    OPENING_CHECKED = "opening_checked"
    GUARDRAIL_BLOCKED = "guardrail_blocked"
    CONVERSATION_ENDED = "conversation_ended"
    RESULT_READY = "result_ready"
    MESSAGE_SENT = "message_sent"
    LANGUAGE_CHANGED = "language_changed"
    CALL_ROUTED = "call_routed"


class FactSpec(BaseModel):
    """One thing a conversation has to find out."""

    name: str = Field(description="Short identifier, used when the fact is recorded")
    description: str = Field(description="What to find out, in plain words")
    required: bool = True
    check: Literal["yes_no", "number", "time", "text"] = Field(
        default="text", description="How the verifier checks the value against the quote (backend/verifier.py)")


class ConversationRecord(BaseModel):
    """Everything the voice agent is given for one call.

    The agent can only share what is in `shareable`. Things it must not reveal,
    such as the patient's name on an availability call, are never put in the
    record at all, so the prompt cannot leak them; `withheld` only tells the agent
    how to answer if it is asked for them.
    """

    kind: str = Field(description="An entry name from voice/kinds.yaml")
    language: Language
    goal: str
    facts_to_collect: list[FactSpec]
    shareable: dict[str, str] = Field(default_factory=dict, description="Label to value")
    withheld: list[str] = Field(default_factory=list, description="Descriptions only, no values")
    known: list[str] = Field(default_factory=list, description="Facility notes recalled before the call")
    opening_requirements: list[str] = Field(default_factory=list)
    second_turn_requirements: list[str] = Field(default_factory=list, description="Once they confirm who answered")
    time_cap_seconds: int
    wrap_up_at_seconds: int | None = Field(
        default=None, description="When the agent is told to start closing the conversation"
    )


class CollectedFact(BaseModel):
    """A fact found in a call, with where it came from."""

    name: str
    value: str = Field(description="Normalised value, for example a number of units or a time")
    said_as: str = Field(description="The words the other person used")
    evidence_seq: int | None = Field(
        default=None, description="Sequence number of the transcript line it came from"
    )
    verified: bool | None = Field(
        default=None, description="Set by the verifier's checks; None until they have run"
    )


class TranscriptLine(BaseModel):
    """One spoken line of a call, numbered in order."""

    seq: int
    speaker: str = Field(description="agent or other")
    text: str


class CallResult(BaseModel):
    """What the agent recorded live during a call (a cross-check for the verifier)."""

    outcome: Outcome
    facts: list[CollectedFact] = Field(default_factory=list)
    notes: str = ""
    language_spoken: Language | None = None
    do_not_call: bool = Field(default=False, description="They asked not to be called again")

    def fact(self, name: str) -> CollectedFact | None:
        return next((f for f in self.facts if f.name == name), None)


class VerifiedFact(BaseModel):
    """A fact the verifier found in a call's transcript (build/LLD.md, section 9.1)."""

    name: str
    value: str
    quote: str = Field(description="The other side's exact words")
    line_no: int = Field(description="The transcript line the quote is from (1-based)")
    confirmed: bool = Field(default=False, description="Set by code checks only; the model's view is ignored")
    reason: str = Field(default="", description="Why it is not confirmed; empty when confirmed")


class CallOutcome(BaseModel):
    """A call's verified result: what the console shows and the ranking uses."""

    call_id: str
    kind: str
    outcome: Outcome
    model_outcome: Outcome = Field(description="What the model chose before the code checks")
    facts: list[VerifiedFact] = Field(default_factory=list)
    language: Language
    summary_en: str = Field(description="One line for the console, built from confirmed facts only")

    def confirmed(self, name: str) -> VerifiedFact | None:
        return next((f for f in self.facts if f.name == name and f.confirmed), None)


class Event(BaseModel):
    """One entry in a request's ordered event stream."""

    id: int
    request_id: str
    call_id: str | None
    seq: int
    type: str
    payload: dict[str, Any]
    created_at: str
