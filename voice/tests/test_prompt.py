"""Tests for LifeCall's call types, the record builder and the prompt builder."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from backend.models import Language, Outcome, outcome_meanings
from voice.engine.kinds import KINDS_PATH, build_record, get_kind, load_kinds
from voice.engine.prompt import build_instructions, status_note

ENGINE_DIR = Path(__file__).resolve().parent.parent / "engine"

NEED = {"blood group": "O negative", "component": "packed red blood cells", "units needed": "2"}


def availability_record(language: Language = Language.TELUGU):
    return build_record("blood_bank_availability", language, time_cap_seconds=180, wrap_up_at_seconds=150,
                        shareable=NEED)


# --- call types --------------------------------------------------------------

def test_both_call_types_load_and_are_phone_calls() -> None:
    kinds = load_kinds()
    assert {"blood_bank_availability", "hold_request"} <= set(kinds)
    assert all(kind.channel == "phone" for kind in kinds.values())


def test_availability_call_asks_for_stock_units_and_hold() -> None:
    kind = get_kind("blood_bank_availability")
    required = [f.name for f in kind.facts if f.required]
    assert required == ["available", "units", "hold_possible"]
    assert {"hold_until", "documents", "contact_person", "charges_mentioned"} <= {f.name for f in kind.facts}


def test_calls_never_claim_to_be_human_and_say_ai_when_asked() -> None:
    for name in ("blood_bank_availability", "hold_request"):
        kind = get_kind(name)
        assert any("claim to be a person" in item for item in kind.opening_must_not)
        rules = " ".join(kind.rules)
        assert "AI assistant" in rules and "Never claim to be human" in rules


def test_calls_never_talk_price_or_give_medical_advice() -> None:
    for name in ("blood_bank_availability", "hold_request"):
        kind = get_kind(name)
        rules = " ".join(kind.rules).lower()
        assert "never negotiate or ask about price" in rules
        assert "never give medical advice" in rules
        assert "another blood group" in rules
        assert any("price" in item for item in kind.opening_must_not)


def test_patient_name_is_withheld_on_availability_calls() -> None:
    kind = get_kind("blood_bank_availability")
    assert "the patient's name" in kind.withheld
    assert any("patient's name" in item for item in kind.opening_must_not)


def test_each_call_type_has_its_own_outcomes() -> None:
    assert Outcome.AVAILABLE in outcome_meanings("blood_bank_availability")
    assert Outcome.HOLD_CONFIRMED not in outcome_meanings("blood_bank_availability")
    assert Outcome.HOLD_CONFIRMED in outcome_meanings("hold_request")
    assert Outcome.AVAILABLE not in outcome_meanings("hold_request")


def test_a_call_type_with_an_unknown_tool_is_refused(tmp_path) -> None:
    path = tmp_path / "kinds.yaml"
    path.write_text(KINDS_PATH.read_text(encoding="utf-8").replace(
        "tools: [record_fact, set_outcome, mark_do_not_call, end_conversation]",
        "tools: [record_fact, book_ambulance, end_conversation]", 1), encoding="utf-8")
    with pytest.raises(ValueError):
        load_kinds(path)


def test_unknown_call_type_is_an_error() -> None:
    with pytest.raises(KeyError):
        get_kind("no_such_kind")


# --- instructions ------------------------------------------------------------

def test_instructions_carry_the_need_and_withheld_items() -> None:
    text = build_instructions(availability_record(), "female")
    assert "O negative" in text and "packed red blood cells" in text
    assert "# What you must not share" in text and "the patient's name" in text
    assert "Start in Telugu" in text
    assert "never claim to be a human" in text


def test_telugu_call_gets_the_telugu_and_hindi_style_guides() -> None:
    text = build_instructions(availability_record(Language.TELUGU), "female")
    assert "# How to talk in Telugu" in text and "# How to talk in Hindi" in text


def test_status_note_lists_what_is_missing() -> None:
    note = status_note(availability_record(), {"available"}, seconds_elapsed=30)
    assert "Still to find out: units, hold_possible." in note
    assert "never to be read aloud" in note


# --- no hard-coding ----------------------------------------------------------

def test_engine_and_call_types_contain_no_places_facilities_or_scripted_indian_text() -> None:
    """The engine and call types hold requirements only: no fixed sentences, places,
    facilities, groups or Indian-script text (AgentHire's rule, kept for LifeCall)."""
    files = [KINDS_PATH, *ENGINE_DIR.glob("*.py")]
    banned = re.compile(r"Hyderabad|Gachibowli|Secunderabad|Kukatpally|Apollo|Osmania|Gandhi Hospital|"
                        r"O negative|O-ve|\bAB\+|\bB\+", re.IGNORECASE)
    indian_script = re.compile(r"[ऀ-ॿఀ-౿]")  # Devanagari and Telugu
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert not banned.search(text), f"{path.name} names a place, facility or blood group"
        assert not indian_script.search(text), f"{path.name} contains scripted Hindi or Telugu text"
