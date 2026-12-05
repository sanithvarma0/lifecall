"""Tests for simulated blood banks: behaviours, personas and their instructions (LLD 5.3)."""

from __future__ import annotations

import random
import re

from backend.persona import (PERSONAS_PATH, assign_behaviours, behaviour_names, build_persona,
                             persona_instructions)
from backend.settings import get_settings

NEED = {"group": "O negative", "component": "packed red blood cells", "units": "2"}


def test_the_lld_behaviours_and_short_answers_are_defined() -> None:
    assert set(behaviour_names()) == {"as_portal", "none_today", "one_unit_needs_form", "busy_call_back",
                                      "no_answer", "switch_to_hindi", "short_answers"}


def test_demo_uses_the_fixed_order_from_config() -> None:
    order = get_settings().raw["demo"]["behaviours"]
    assert assign_behaviours(len(order), demo_script=True) == order
    assert assign_behaviours(len(order) + 1, demo_script=True)[-1] == order[0]


def test_random_behaviours_come_from_the_defined_set() -> None:
    drawn = assign_behaviours(50, demo_script=False, rng=random.Random(1))
    assert set(drawn) <= set(behaviour_names()) and len(set(drawn)) > 2


def test_stock_follows_the_behaviour() -> None:
    rng = random.Random(2)
    assert build_persona("X", NEED, "none_today", "te", stock_hint=5, rng=rng).stock == 0
    assert build_persona("X", NEED, "one_unit_needs_form", "te", stock_hint=5, rng=rng).stock == 1
    assert build_persona("X", NEED, "as_portal", "te", stock_hint=5, rng=rng).stock == 5
    assert build_persona("X", NEED, "as_portal", "te", rng=rng).stock == 3        # default when no hint


def test_instructions_carry_the_facility_behaviour_and_stock() -> None:
    persona = build_persona("Omega Hospital Blood Centre", NEED, "one_unit_needs_form", "te",
                            area="Gachibowli", rng=random.Random(3))
    text = persona_instructions(persona)
    assert "Omega Hospital Blood Centre, Gachibowli" in text and "Start in Telugu" in text
    assert "right now are 1" in text and "requisition form" in text
    assert persona.staff_name in text and "{" not in text            # every placeholder filled


def test_personas_hold_requirements_not_scripted_indian_text() -> None:
    text = PERSONAS_PATH.read_text(encoding="utf-8")
    assert not re.search(r"[ऀ-ॿఀ-౿]", text)
