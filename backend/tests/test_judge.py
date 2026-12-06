"""Judges' test modes (backend/judge.py): the judge's phone, real blood banks, and the site-wide caps.
Fake numbers only; nothing is dialled."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend import judge
from backend.guardrails import HOLD, can_dial
from backend.main import create_app
from backend.events import MemoryEvents
from backend.settings import get_settings
from backend.tests.test_api import fake_store  # noqa: F401  (fixture)
from voice.engine.kinds import get_kind

JUDGE = "+919812345678"      # fake mobile
BANK = "+914023456789"       # fake landline
FACILITY = {"id": "erk_1", "source": "eraktkosh", "active": True, "do_not_call": False, "erk_phone": BANK}


@pytest.fixture(autouse=True)
def fresh_counts():
    judge.reset_for_tests()
    yield
    judge.reset_for_tests()


def settings(**update):
    base = get_settings()
    raw = {**base.raw, "judge": {**base.raw["judge"], "enabled": update.pop("enabled", True)}}
    return base.model_copy(update={"test_mode": True, "raw": raw, **update})


def dial(call_mode, *, kind="blood_bank_availability", in_use=(), live_real=0, phone=BANK, **kw):
    return can_dial(FACILITY, "real", request_calls=[], lines_in_use=in_use, settings=settings(**kw), kind=kind,
                    call_mode=call_mode, judge_phone=JUDGE, facility_phone=phone, live_real=live_real)


def test_the_judges_phone_rings_in_my_phone_mode() -> None:
    decision = dial("my_phone")
    assert decision.allowed and decision.dial_to == JUDGE and decision.answered_by == "judge_phone"
    assert not dial("my_phone", in_use=[JUDGE]).allowed


def test_real_mode_rings_the_blood_bank_only_for_availability_and_within_the_site_cap() -> None:
    decision = dial("real")
    assert decision.allowed and decision.dial_to == BANK and decision.answered_by == "real_facility"
    assert not dial("real", kind=HOLD).allowed
    assert not dial("real", live_real=3).allowed
    assert not dial("real", in_use=[BANK]).allowed
    assert not dial("real", phone="12").allowed


def test_with_test_mode_off_nothing_is_dialled_in_any_mode() -> None:
    for mode in ("my_phone", "real"):
        assert not dial(mode, test_mode=False).allowed


def test_demo_mode_still_rings_only_the_builders_phone() -> None:
    decision = dial("demo", allowed_numbers=[JUDGE], demo_route_phone=JUDGE)
    assert decision.answered_by == "builder_test_mode"


def test_admit_needs_a_mobile_and_keeps_the_daily_caps() -> None:
    s = settings()
    assert judge.admit("demo", "", s) == ""
    with pytest.raises(judge.Refused):
        judge.admit("my_phone", "040 2345 6789", s)  # a landline
    with pytest.raises(judge.Refused, match="switched off"):
        judge.admit("real", "", settings(enabled=False))
    assert judge.admit("my_phone", "98123 45678", s) == JUDGE
    for _ in range(4):
        judge.admit("my_phone", JUDGE, s)
    with pytest.raises(judge.Refused, match="its 5"):
        judge.admit("my_phone", JUDGE, s)
    for _ in range(judge.rules(s)["real_requests_per_day"]):
        judge.admit("real", "", s)
    with pytest.raises(judge.Refused):
        judge.admit("real", "", s)


def test_phone_tests_are_capped_across_all_numbers() -> None:
    s = settings()
    numbers = [f"+9198123456{i:02d}" for i in range(judge.rules(s)["phone_requests_per_day"])]
    for number in numbers:
        judge.admit("my_phone", number, s)
    with pytest.raises(judge.Refused, match="used up"):
        judge.admit("my_phone", "+919812349999", s)


def test_the_api_admits_a_judge_mode_and_stores_no_phone(fake_store) -> None:  # noqa: F811
    requests, _, audits = fake_store
    started = []
    app = create_app(settings(), event_store=MemoryEvents(),
                     start_run=lambda app, rid, need, body: started.append(body))
    client = TestClient(app)
    body = {"group": "O-", "component": "PRBC", "units": 2, "area_text": "Gachibowli", "lat": 17.44, "lng": 78.35}
    assert client.post("/api/requests", json={**body, "call_mode": "my_phone", "judge_phone": "12"}).status_code == 403
    ok = client.post("/api/requests", json={**body, "call_mode": "my_phone", "judge_phone": "9812345678"})
    assert ok.status_code == 201
    assert started[0].judge_phone_e164 == JUDGE
    assert JUDGE not in str(requests) and "9812345678" not in str(requests) and JUDGE not in str(audits)


def test_a_real_blood_bank_hears_an_ai_enquiry_never_a_waiting_patient() -> None:
    kind = get_kind("blood_bank_test_check")
    opening = " ".join(kind.opening_requirements)
    assert "AI assistant" in opening and "enquiry" in opening
    assert any("patient is waiting" in item for item in kind.opening_must_not)
    rules = " ".join(kind.rules)
    assert "Never claim to be human" in rules and "no patient is waiting" in rules
    assert "Never ask them to keep units aside" in rules
    assert [f.name for f in kind.facts] == [f.name for f in get_kind("blood_bank_availability").facts]
