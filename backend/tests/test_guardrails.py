"""Tests for can_dial: who may be dialled, and which test phone rings. Fake numbers only."""

from __future__ import annotations

from backend.guardrails import can_dial, route_phones
from backend.settings import get_settings

PHONE_A = "+919876543210"   # fake test phones
PHONE_B = "+919876501234"
FACILITY = {"id": "erk_1", "source": "eraktkosh", "active": True, "do_not_call": False,
            "erk_phone": "+914012345678"}


def settings(*, test_mode: bool = True, allowed=(PHONE_A, PHONE_B), route: str = PHONE_A, max_calls: int = 8):
    base = get_settings()
    return base.model_copy(update={"test_mode": test_mode, "allowed_numbers": list(allowed),
                                   "demo_route_phone": route,
                                   "calls": base.calls.model_copy(update={"max_per_request": max_calls})})


def dial(facility=FACILITY, mode="real", calls=(), in_use=(), **kw):
    return can_dial(facility, mode, request_calls=calls, lines_in_use=in_use, settings=settings(**kw))


def test_a_real_call_rings_a_test_phone_never_the_facility() -> None:
    decision = dial()
    assert decision.allowed and decision.dial_to == PHONE_A and decision.answered_by == "builder_test_mode"
    assert decision.dial_to != FACILITY["erk_phone"]


def test_test_mode_off_dials_nothing() -> None:
    decision = dial(test_mode=False)
    assert not decision.allowed and "never dials a real facility" in decision.reason


def test_only_active_eraktkosh_facilities_not_do_not_call() -> None:
    assert not dial(facility={**FACILITY, "source": "places"}).allowed
    assert not dial(facility={**FACILITY, "active": False}).allowed
    assert "asked not to be called" in dial(facility={**FACILITY, "do_not_call": True}).reason


def test_two_real_calls_at_once_ring_two_different_phones() -> None:
    first = dial()
    second = dial(in_use={first.dial_to})
    assert second.allowed and second.dial_to == PHONE_B
    third = dial(in_use={PHONE_A, PHONE_B})
    assert not third.allowed and "no free test phone" in third.reason


def test_with_one_test_phone_only_one_real_call_runs_at_a_time() -> None:
    assert dial(allowed=(PHONE_A,)).allowed
    assert not dial(allowed=(PHONE_A,), in_use={PHONE_A}).allowed


def test_the_route_phone_must_be_one_of_the_allowed_numbers() -> None:
    assert route_phones(settings(allowed=(PHONE_B,), route=PHONE_A)) == [PHONE_B]
    assert not dial(allowed=(), route=PHONE_A).allowed


def test_simulated_calls_ring_no_phone_but_obey_the_same_limits() -> None:
    decision = dial(mode="simulated", in_use={PHONE_A, PHONE_B})
    assert decision.allowed and decision.dial_to == "" and decision.answered_by == "simulated"
    assert not dial(mode="simulated", test_mode=False).allowed


def test_one_call_per_facility_plus_one_retry_after_no_answer() -> None:
    answered = [{"facility_id": "erk_1", "status": "verified"}]
    assert "already called" in dial(calls=answered).reason
    no_answer = [{"facility_id": "erk_1", "status": "no_answer"}]
    assert dial(calls=no_answer).allowed
    twice = no_answer + [{"facility_id": "erk_1", "status": "no_answer"}]
    assert "twice" in dial(calls=twice).reason


def test_a_request_cannot_exceed_its_calls() -> None:
    others = [{"facility_id": f"erk_{i}", "status": "verified"} for i in range(2, 4)]
    assert "used all 2" in dial(calls=others, max_calls=2).reason


def test_the_audit_entry_masks_the_number() -> None:
    entry = dial().audit_entry("erk_1", "r_1", "real")
    assert entry["dial_to_masked"].endswith("****") and PHONE_A not in str(entry)
