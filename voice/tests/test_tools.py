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


def test_available_blood_bank_must_be_asked_units_before_ending() -> None:
    state, _ = make_state()
    state.person_said("yes it is available")
    call_tool(state, "record_fact", {"name": "available", "value": "yes", "said_as": "yes it is available"})
    call_tool(state, "set_outcome", {"outcome": "available"})
    refused = call_tool(state, "end_conversation", {"reason": "done"})
    assert refused.startswith("Refused") and "units" in refused and "hold" not in refused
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

# Call f26a (6 Dec), as it happened: the bank said only "they are there" (Telugu, no number).
THERE_ARE = "\u0c09\u0c28\u0c4d\u0c28\u0c3e\u0c2f\u0c02\u0c21\u0c3f."          # "unnayandi."
NONE_LEFT = "\u0c32\u0c47\u0c35\u0c02\u0c21\u0c3f"                              # "levandi"
FIVE_UNITS = "\u0c10\u0c26\u0c41 \u0c2f\u0c42\u0c28\u0c3f\u0c1f\u0c4d\u0c38\u0c4d \u0c09\u0c28\u0c4d\u0c28\u0c3e\u0c2f\u0c3f"


def test_a_number_their_words_do_not_state_is_refused_and_the_agent_told_to_ask() -> None:
    """Call f26a: units = 2 quoting "unnayandi" was accepted, the tool said every fact was found,
    and the agent hung up while the bank was answering."""
    state, _ = make_state()
    state.person_said(THERE_ARE)
    available = call_tool(state, "record_fact", {"name": "available", "value": "yes", "said_as": THERE_ARE})
    assert available.startswith("Recorded available")
    refused = call_tool(state, "record_fact", {"name": "units", "value": "2", "said_as": THERE_ARE})
    assert refused.startswith("Refused: the number is not in their words")
    assert not refused.startswith("Refused: the other person has not said that")  # the worker must not keep retrying it
    assert "ask them" in refused and "units" not in state.facts
    assert "units" in state.missing_required
    state.person_said(FIVE_UNITS)
    assert call_tool(state, "record_fact", {"name": "units", "value": "5", "said_as": FIVE_UNITS}).startswith(
        "Recorded units")


def test_a_yes_no_value_must_agree_with_their_words() -> None:
    state, _ = make_state()
    state.person_said(NONE_LEFT)
    assert call_tool(state, "record_fact", {"name": "available", "value": "yes", "said_as": NONE_LEFT}).startswith(
        "Refused: recorded as yes, but their words say no")
    assert call_tool(state, "record_fact", {"name": "available", "value": "no", "said_as": NONE_LEFT}).startswith(
        "Recorded available")


def test_none_left_counts_as_zero_units() -> None:
    state, _ = make_state()
    state.person_said(NONE_LEFT)
    assert call_tool(state, "record_fact", {"name": "units", "value": "0", "said_as": NONE_LEFT}).startswith(
        "Recorded units")


def test_the_last_fact_found_still_says_to_wait_for_an_answer() -> None:
    state, _ = make_state()
    state.person_said("yes, five units are there; bring the requisition form and a sample")
    for name, value, said in [("available", "yes", "yes"), ("units", "5", "five units"),
                              ("documents", "requisition form and a sample", "bring the requisition form")]:
        if name in state.fact_names:
            result = call_tool(state, "record_fact", {"name": name, "value": value, "said_as": said})
    assert "All required facts are found" in result and "wait for their answer" in result
