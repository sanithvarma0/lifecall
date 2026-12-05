"""Tests for the check on the agent's summary (5 Dec: "hold possible for 2 hours" was invented)."""

from __future__ import annotations

from agent.summary_check import built_summary, checked_summary, unconfirmed

NEED = {"group": "O-", "component": "PRBC", "units": 2}
MEDICOVER = {"name": "Medicover Hospital Blood Centre", "outcome": "available", "status": "verified",
             "answered_by": "simulated blood bank",
             "confirmed_facts": [{"name": "available", "value": "yes", "quote": "ఉన్నాయండి"},
                                 {"name": "units", "value": "5", "quote": "5 units ఉన్నాయి"},
                                 {"name": "hold_possible", "value": "yes", "quote": "పెడతాం"}]}
KIMS = {"name": "KIMS", "outcome": "not_available", "status": "verified", "answered_by": "simulated blood bank",
        "confirmed_facts": [{"name": "available", "value": "no", "quote": "లేవు"}]}


def test_the_invented_hold_time_is_caught_even_though_2_is_the_units_requested() -> None:
    text = "1. Medicover: confirmed 5 units available, hold possible for 2 hours (simulated)."
    assert unconfirmed(text, [MEDICOVER, KIMS], NEED) == ["2 hours"]


def test_confirmed_and_requested_unit_counts_pass_and_other_numbers_are_ignored() -> None:
    text = "1. Medicover (3.4 km): 5 units available; you asked for 2 units. 2. KIMS: none."
    assert unconfirmed(text, [MEDICOVER, KIMS], NEED) == []


def test_a_confirmed_hold_time_may_be_stated_in_12_or_24_hour_form() -> None:
    held = {**MEDICOVER, "confirmed_facts": [*MEDICOVER["confirmed_facts"],
                                              {"name": "hold_until", "value": "17:00", "quote": "5 గంటల వరకు"}]}
    assert unconfirmed("Held until 5 pm.", [held], NEED) == []
    assert unconfirmed("Held until 6 pm.", [held], NEED) == ["6 pm"]


def test_a_failing_summary_is_replaced_by_one_built_from_verified_outcomes() -> None:
    shown, problems = checked_summary("Medicover: hold for 2 hours.", [KIMS, MEDICOVER], NEED)
    assert problems == ["2 hours"]
    assert shown.splitlines()[0].startswith("1. Medicover Hospital Blood Centre: available; available: yes, units: 5")
    assert "hours" not in shown and "(answered by simulated blood bank)" in shown


def test_a_good_summary_is_kept_and_an_empty_one_is_built() -> None:
    good = "1. Medicover: 5 units, hold possible (simulated)."
    assert checked_summary(good, [MEDICOVER], NEED) == (good, [])
    assert checked_summary("", [], NEED) == ("No centre confirmed.", ["the agent wrote no summary"])
    assert built_summary([]) == "No centre confirmed."
