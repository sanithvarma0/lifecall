"""Tests for the call state and the four live tools, on LifeCall's call types."""

from __future__ import annotations

from backend.models import EventType, Language, Outcome
from voice.engine.kinds import build_record
from voice.engine.state import ConversationState
from voice.engine.tools import call_tool, tool_specs


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make_state(kind: str = "blood_bank_availability", clock: FakeClock | None = None):
    events: list[tuple[EventType, dict]] = []
    record = build_record(kind, Language.TELUGU, time_cap_seconds=180, wrap_up_at_seconds=150,
                          shareable={"blood group": "O negative", "component": "packed red blood cells"})
    state = ConversationState(record, emit=lambda type_, payload: events.append((type_, payload)),
                              clock=clock or FakeClock())
    return state, events


def test_specs_offer_the_four_tools_with_this_call_types_outcomes() -> None:
    state, _ = make_state()
    specs = {s["function"]["name"]: s["function"] for s in tool_specs(state)}
    assert list(specs) == ["record_fact", "set_outcome", "mark_do_not_call", "end_conversation"]
    outcomes = specs["set_outcome"]["parameters"]["properties"]["outcome"]["enum"]
    assert "available" in outcomes and "hold_confirmed" not in outcomes


def test_a_fact_must_quote_the_other_side() -> None:
    state, _ = make_state()
    refused = call_tool(state, "record_fact", {"name": "units", "value": "3", "said_as": "three units"})
    assert refused.startswith("Refused")
    state.person_said("yes, we have three units of it")
    accepted = call_tool(state, "record_fact", {"name": "units", "value": "3", "said_as": "three units"})
    assert accepted.startswith("Recorded units")
    assert state.facts["units"].value == "3"


def test_available_blood_bank_must_be_asked_units_and_hold_before_ending() -> None:
    state, _ = make_state()
    state.person_said("yes it is available")
    call_tool(state, "record_fact", {"name": "available", "value": "yes", "said_as": "yes it is available"})
    call_tool(state, "set_outcome", {"outcome": "available"})
    refused = call_tool(state, "end_conversation", {"reason": "done"})
    assert refused.startswith("Refused") and "units" in refused and "hold_possible" in refused
    assert not state.ended


def test_wrap_up_time_allows_ending_with_what_was_found() -> None:
    clock = FakeClock()
    state, _ = make_state(clock=clock)
    call_tool(state, "set_outcome", {"outcome": "available"})
    clock.now += 151
    assert call_tool(state, "end_conversation", {"reason": "time"}) == "Ending the conversation."


def test_not_available_can_end_at_once() -> None:
    state, _ = make_state()
    call_tool(state, "set_outcome", {"outcome": "not_available"})
    assert call_tool(state, "end_conversation", {"reason": "none in stock"}) == "Ending the conversation."
    assert state.ended


def test_ending_needs_an_outcome_first() -> None:
    state, _ = make_state()
    assert call_tool(state, "end_conversation", {"reason": "bye"}).startswith("Refused: call set_outcome first")


def test_outcome_from_the_other_call_type_is_refused() -> None:
    state, _ = make_state()
    assert call_tool(state, "set_outcome", {"outcome": "hold_confirmed"}).startswith("Refused")
    hold, _ = make_state("hold_request")
    assert call_tool(hold, "set_outcome", {"outcome": "hold_confirmed"}) == "Outcome set to hold_confirmed."


def test_do_not_call_sets_declined_and_closes_after_the_next_reply() -> None:
    state, events = make_state()
    call_tool(state, "mark_do_not_call", {})
    assert state.do_not_call and state.outcome is Outcome.DECLINED
    state.after_agent_reply()
    assert state.ended
    assert EventType.TOOL_CALLED in [type_ for type_, _ in events]


def test_language_follows_three_words_in_another_script() -> None:
    state, events = make_state()
    state.person_said("हाँ जी बोलिए")  # three Hindi words
    assert state.reply_language is Language.HINDI
    assert (EventType.LANGUAGE_CHANGED, {"language": "hi"}) in events


def test_a_refused_quote_shows_their_latest_words_to_copy() -> None:
    """Second Hindi test call (4 Dec): the model quoted "unit" in English letters, the transcript
    had it in Devanagari, and the quote was refused five times with nothing to correct it by."""
    state, _ = make_state()
    state.person_said("hello")
    state.person_said("only one yoonit is there")
    refused = call_tool(state, "record_fact", {"name": "units", "value": "1", "said_as": "only one unit"})
    assert refused.startswith("Refused: the other person has not said that")
    assert '"hello" | "only one yoonit is there"' in refused and "exactly as written there" in refused
    recorded = call_tool(state, "record_fact", {"name": "units", "value": "1", "said_as": "only one yoonit is there"})
    assert recorded.startswith("Recorded units")