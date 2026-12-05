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


def test_availability_call_asks_for_stock_and_units_only() -> None:
    """Builder's decision (5 Dec): the availability call is an enquiry only; holds are the hold call's job."""
    kind = get_kind("blood_bank_availability")
    required = [f.name for f in kind.facts if f.required]
    assert required == ["available", "units"]
    assert {"documents", "contact_person", "charges_mentioned"} <= {f.name for f in kind.facts}
    assert not {"hold_possible", "hold_until"} & {f.name for f in kind.facts}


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


def test_offered_another_group_it_does_not_judge_whether_it_would_work() -> None:
    """Audition call 2 (4 Dec): offered AB, the agent said other groups 'won't work', a medical claim."""
    for name in ("blood_bank_availability", "hold_request"):
        rules = " ".join(get_kind(name).rules)
        assert "do not say whether it would work" in rules and "the requirement is for this one only" in rules


def test_sent_elsewhere_it_notes_the_place_and_never_offers_to_dial() -> None:
    """Audition call 3 (4 Dec): told to ask elsewhere, the agent offered to call a number itself."""
    kind = get_kind("blood_bank_availability")
    assert "referred_to" in {f.name for f in kind.facts if not f.required}
    rules = " ".join(kind.rules)
    assert "Never say you will call it yourself" in rules


def test_refusing_a_detail_does_not_make_it_not_available() -> None:
    """Hindi test call (4 Dec): 'yes' then 'the count is confidential' was set as not available."""
    meanings = outcome_meanings("blood_bank_availability")
    assert "even if they would not say how many units" in meanings[Outcome.AVAILABLE]
    assert "not when they only refused to share details" in meanings[Outcome.NOT_AVAILABLE]


def test_style_guides_address_hospital_staff_without_familiar_terms() -> None:
    """Both guides came from AgentHire (tradespeople); every Hindi line had 'bhaiya' on 4 Dec."""
    style_dir = Path(__file__).resolve().parent.parent / "style"
    for name in ("te.yaml", "hi.yaml"):
        text = (style_dir / name).read_text(encoding="utf-8")
        assert "hospital or blood-bank staff" in text and "Never call them" in text
        assert "charge" not in text.lower()  # LifeCall never talks price


def test_greets_once_never_repeats_a_sentence_and_is_not_baited() -> None:
    """Noisy-line call A and the re-test (4 Dec): the agent greeted again whenever greeted, and
    asked the same sentence about ten times when the builder kept saying "ask again"."""
    text = build_instructions(availability_record(), "female")
    assert "Start your first turn with a short greeting, even if they said hello first" in text
    assert "After your first turn, never greet again" in text
    assert "Begin with a short greeting" in get_kind("blood_bank_availability").opening_requirements[0]
    assert "Never say the same sentence twice" in text
    assert "do not play along" in text and "say you will call back later" in text
    end_when = get_kind("blood_bank_availability").end_when
    assert "they still refuse or keep teasing" in end_when and "A bad line or a question from them is not a refusal" in end_when
    assert "A bad line is not a refusal" in text


def test_opening_names_the_component_as_staff_say_it() -> None:
    """Most first replies on 4 Dec were "not understood": the full English component name is hard on a phone."""
    reqs = " ".join(get_kind("blood_bank_availability").opening_requirements)
    assert "short name blood-bank staff use" in reqs and "two short sentences" in reqs


def test_patient_name_is_withheld_on_availability_calls() -> None:
    kind = get_kind("blood_bank_availability")
    assert "the patient's name" in kind.withheld
    assert any("patient's name" in item for item in kind.opening_must_not)


def test_asked_for_patient_details_it_calls_itself_an_enquiry_and_moves_on() -> None:
    """Builder's decision after the first real call (4 Dec): three refusals in a row blocked it."""
    rules = " ".join(get_kind("blood_bank_availability").rules)
    assert "enquiry call" in rules and "call back to confirm" in rules and "do not keep refusing" in rules
    assert "never ask again whether it is available" in rules
    assert "Never ask them to keep units aside, and never ask whether they would" in rules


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
    assert "Still to find out: units." in note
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


def test_live_worker_keeps_timings_in_config_and_model_notes_in_the_prompt() -> None:
    """Builder's check (4 Dec): no tunable value or model-facing wording hard-coded in the worker."""
    worker = (Path(__file__).resolve().parent.parent / "worker.py").read_text(encoding="utf-8")
    # Numbers and text only: LIVE_LANGUAGES (te -> te-IN) is a fixed code table, not a setting.
    assert not re.search(r"^[A-Z_]+\s*=\s*[\d(\"']", worker, re.MULTILINE), "module-level constant in worker.py"
    assert "Say nothing" not in worker and "This note is for you" not in worker

def test_wrong_number_only_when_they_say_so() -> None:
    """Tease test (4 Dec): a joke ("chicken biryani undi") was set as a wrong number."""
    rules = " ".join(get_kind("blood_bank_availability").rules)
    assert "wrong number only when they say" in rules and "ask once whether you have reached" in rules
    assert "dialled the wrong number" in rules
    assert "ask first" in outcome_meanings("blood_bank_availability")[Outcome.WRONG_NUMBER]


def test_a_settled_outcome_asks_for_the_goodbye() -> None:
    from voice.engine.prompt import CUES

    assert "This outcome ends the call" in CUES["settled"] and "say nothing more" in CUES["settled"]

def test_a_condition_is_not_a_no() -> None:
    """Call f76b (5 Dec): "only for our own patients" was set as not available."""
    kind = get_kind("blood_bank_availability")
    assert "conditions" in {f.name for f in kind.facts if not f.required}
    assert "A condition is not a no" in " ".join(kind.rules)
    assert "set a condition" in outcome_meanings("blood_bank_availability")[Outcome.NOT_AVAILABLE]
    text = build_instructions(availability_record(), "female")
    assert "Never ask something and say goodbye in the same turn" in text