"""Tests for the voice intake's code checks and instructions (no model, no LiveKit)."""

from __future__ import annotations

import re

from voice.intake import IntakeState, instructions


def test_a_group_without_positive_or_negative_is_refused_back_to_the_model() -> None:
    state = IntakeState(area_known=True)
    result = state.update(group="AB", units=2)
    assert state.group is None and state.units == 2
    assert "positive or negative" in result["refused"][0]
    assert result["still_missing"] == ["group", "component"]


def test_known_codes_fill_the_request_and_nothing_is_missing() -> None:
    state = IntakeState(area_known=True)
    state.update(group="AB+", component="PRBC")
    result = state.update(units=2)
    assert result["still_missing"] == []
    assert state.message() == {"type": "update", "group": "AB+", "component": "PRBC", "units": 2, "urgency": "now",
                               "area": None, "missing": []}


def test_units_out_of_range_and_unknown_components_are_refused() -> None:
    state = IntakeState(area_known=True)
    result = state.update(units=40, component="blood")
    assert state.units is None and state.component is None and len(result["refused"]) == 2


def test_the_area_is_asked_for_only_when_the_console_does_not_know_it() -> None:
    assert IntakeState(area_known=False).missing() == ["group", "component", "units", "area"]
    state = IntakeState(area_known=False)
    state.update(area="  Kukatpally  ")
    assert state.area == "Kukatpally" and "area" not in state.missing()
    assert "Do not ask where they are" in instructions("Gachibowli")
    assert "Ask where the blood is needed" in instructions(None)


def test_instructions_are_requirements_not_scripted_indian_text() -> None:
    text = instructions("Gachibowli") + instructions(None)
    assert not re.search(r"[ऀ-ॿఀ-౿]", text)
    assert "never" in text.lower() and "medical advice" in text


def test_the_component_is_asked_in_everyday_words_with_the_doctors_slip_as_the_fallback() -> None:
    text = instructions("Gachibowli")
    assert "Never ask for the component by that word" in text
    assert "packed cells (PRBC), platelets, or plasma (FFP)" in text
    assert "doctor's slip" in text and "never pick one for them" in text


def test_the_reply_language_follows_the_persons_script_and_english_words_do_not_switch_it() -> None:
    state = IntakeState(area_known=True)
    assert state.update(units=2)["reply_in"] == "English"
    # The builder's test on 6 Dec: Telugu, then an answer in English numbers and blood names.
    assert state.person_said("తెలుగులో మాట్లాడగలరా? నాకు AB పాజిటివ్ బ్లడ్ కావాలి.") == "te"
    assert state.person_said("3 units, PRBC.") == "te"
    assert state.person_said("Avunu, correct. Thank you.") == "te"
    assert state.update(group="AB+")["reply_in"] == "Telugu"


def test_a_short_line_does_not_switch_but_two_in_a_row_do() -> None:
    state = IntakeState(area_known=True)
    assert state.person_said("అవును") == "en"  # one word: could be noise
    assert state.person_said("సరే") == "te"     # a second Telugu line in a row
    # Back to English only after two whole English sentences in a row.
    assert state.person_said("Actually can you speak in English please") == "te"
    assert state.person_said("I need two units of O negative blood") == "en"
    assert IntakeState(area_known=True).person_said("मुझे दो यूनिट ब्लड चाहिए") == "hi"


def test_the_instructions_hold_the_language_and_forbid_claims_of_availability() -> None:
    text = instructions("Gachibowli")
    assert "stay in it for the rest of the conversation" in text and "reply_in" in text
    assert "Never say it is available, ready" in text and "never say the request is sent" in text
