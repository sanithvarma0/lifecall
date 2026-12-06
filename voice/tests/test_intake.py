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
