"""Tests for the hold step (S6): the dialling and messaging guards, the SMS text, the agent tools'
refusals, the approval endpoint and the hold call's job data. Fake numbers and centres only; no
network, no Firestore."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from agent import tools
from agent.tools import Run, notify_requester, request_hold
from backend import api as api_module
from backend import batch as batch_module
from backend.batch import BatchState, run_call
from backend.events import MemoryEvents
from backend.guardrails import AVAILABILITY, HOLD, can_dial, can_message
from backend.main import create_app
from backend.messages import hold_sms
from backend.persona import build_persona, persona_instructions
from backend.settings import get_settings

PHONE_A = "+919876543210"  # fake test phone
FACILITY = {"id": "erk_1", "source": "eraktkosh", "active": True, "do_not_call": False, "name": "Test Blood Centre",
            "address": "Road No. 1,  Test Nagar, Hyderabad", "lat": 17.44, "lng": 78.35, "place_id": "p_1",
            "district": "Hyderabad"}
NEED = {"group": "O-", "component": "PRBC", "units": 2}


def settings(*, test_mode: bool = True, sms_enabled: bool = False, max_messages: int = 2):
    base = get_settings()
    raw = {**base.raw, "messages": {**base.raw.get("messages", {}), "sms_enabled": sms_enabled,
                                    "max_per_request": max_messages}}
    return base.model_copy(update={"test_mode": test_mode, "allowed_numbers": [PHONE_A],
                                   "demo_route_phone": PHONE_A, "raw": raw})


def fact(name: str, value: str, ok: bool = True) -> dict:
    return {"name": name, "value": value, "quote": value, "line_no": 1, "confirmed": ok}


def available_call(mode: str = "simulated") -> dict:
    return {"id": "c_1", "facility_id": "erk_1", "facility_name": FACILITY["name"], "kind": AVAILABILITY,
            "mode": mode, "status": "verified", "verified_outcome": "available",
            "queued_at": "2026-12-05T10:00:00+00:00",
            "outcome": {"facts": [fact("available", "yes"), fact("units", "3"), fact("contact_person", "Ravi"),
                                  fact("documents", "requisition form")]}}


def hold_call(outcome: str = "hold_confirmed") -> dict:
    return {"id": "c_2", "facility_id": "erk_1", "facility_name": FACILITY["name"], "kind": HOLD, "mode": "simulated",
            "status": "verified", "verified_outcome": outcome, "verified_at": "2026-12-05T11:00:00+00:00",
            "outcome": {"facts": [fact("hold_confirmed", "yes"), fact("units_held", "2"),
                                  fact("hold_until", "2 hours"), fact("documents", "blood sample", ok=False)]}}


# --- can_dial counts each kind of call on its own ---------------------------------------------

def test_a_hold_call_may_follow_an_availability_call_to_the_same_centre() -> None:
    s = settings()
    earlier = [{"facility_id": "erk_1", "kind": AVAILABILITY, "status": "verified"}]
    assert not can_dial(FACILITY, "simulated", request_calls=earlier, lines_in_use=(), settings=s).allowed
    assert can_dial(FACILITY, "simulated", request_calls=earlier, lines_in_use=(), settings=s, kind=HOLD).allowed
    held = earlier + [{"facility_id": "erk_1", "kind": HOLD, "status": "verified"}]
    assert not can_dial(FACILITY, "simulated", request_calls=held, lines_in_use=(), settings=s, kind=HOLD).allowed


# --- can_message --------------------------------------------------------------------------------

def test_sms_goes_only_to_the_test_phone_and_only_in_test_mode() -> None:
    decision = can_message(request_messages=0, settings=settings(sms_enabled=True))
    assert decision.allowed and decision.send_to == PHONE_A and not decision.preview_only
    off = can_message(request_messages=0, settings=settings(test_mode=False))
    assert not off.allowed and "test mode is off" in off.reason


def test_sms_is_a_preview_until_sending_is_switched_on_and_is_limited_per_request() -> None:
    assert can_message(request_messages=0, settings=settings()).preview_only
    assert not can_message(request_messages=2, settings=settings(max_messages=2)).allowed


# --- the SMS text --------------------------------------------------------------------------------

def test_the_sms_states_only_confirmed_facts_and_labels_a_simulated_centre() -> None:
    body = hold_sms(FACILITY, NEED, availability=available_call(), hold_call=hold_call(), settings=settings(),
                    patient="Test Patient")
    assert body.startswith("LifeCall TEST (simulated blood bank, not real)\n")
    assert (f"For your request: 2 units O- PRBC kept aside for Test Patient at {FACILITY['name']} "
            "for 2 hours from 4:30 pm. Give this name at the counter.") in body
    assert "Road No. 1, Test Nagar, Hyderabad" in body
    assert "query=17.44,78.35&query_place_id=p_1" in body
    assert "Bring: requisition form." in body      # the hold call's documents were not confirmed
    assert "blood sample" not in body


def test_without_a_patient_name_the_sms_does_not_ask_for_one_at_the_counter() -> None:
    body = hold_sms(FACILITY, NEED, availability=available_call(), hold_call=hold_call(), settings=settings())
    assert f"kept aside at {FACILITY['name']} for 2 hours" in body and "counter" not in body


def test_without_a_hold_the_sms_says_it_is_not_held() -> None:
    body = hold_sms(FACILITY, NEED, availability=available_call("real"), hold_call=None, settings=settings())
    assert body.startswith("LifeCall (test mode)\n")
    assert f"available at {FACILITY['name']} (3 units), but not kept aside. Call them before you go." in body


# --- the agent tools refuse without the coordinator's approval -----------------------------------

@pytest.fixture
def run(monkeypatch):
    monkeypatch.setattr(tools, "get_settings", lambda: settings())
    monkeypatch.setattr(tools.store, "audit", lambda entry: None)
    monkeypatch.setattr(tools.store, "update_request", lambda rid, data: None)
    events: list = []
    r = Run("r_1", NEED, 17.44, 78.35, "te", lambda kind, payload: events.append((kind, payload)), real=0,
            simulated=1, found=[FACILITY], calls=[available_call()])
    r.events = events
    tools.RUNS["r_1"] = r
    yield r
    tools.RUNS.pop("r_1", None)


def test_request_hold_refuses_without_approval(run) -> None:
    assert "not approved" in asyncio.run(request_hold("r_1", "erk_1"))["refused"]
    run.hold_approval = {"facility_id": "erk_2"}
    assert "not approved" in asyncio.run(request_hold("r_1", "erk_1"))["refused"]


def test_notify_refuses_until_the_hold_is_confirmed(run) -> None:
    run.hold_approval = {"facility_id": "erk_1"}
    assert "not confirmed" in asyncio.run(notify_requester("r_1", "erk_1"))["refused"]
    run.hold_call = hold_call("hold_refused")
    assert "not confirmed" in asyncio.run(notify_requester("r_1", "erk_1"))["refused"]


def test_notify_after_a_confirmed_hold_previews_the_sms_to_the_masked_test_phone(run) -> None:
    run.hold_approval = {"facility_id": "erk_1"}
    run.hold_call = hold_call()
    result = asyncio.run(notify_requester("r_1", "erk_1"))
    assert result["status"] == "preview" and not result["sent"] and result["to"] == "+91987654****"
    kind, payload = run.events[-1]
    assert kind == "sms.sent" and PHONE_A not in str(payload) and "kept aside" in payload["body"]


# --- the approval endpoint -----------------------------------------------------------------------

def make_app(resumed: list):
    app = create_app(settings(), event_store=MemoryEvents(), start_run=lambda *a: None,
                     resume_run=lambda app, rid: resumed.append(rid))
    return TestClient(app)


def test_hold_approval_checks_the_centre_and_consent_then_resumes_the_agent(run, monkeypatch) -> None:
    monkeypatch.setattr(api_module.store, "update_request", lambda rid, data: None)
    monkeypatch.setattr(api_module.store, "audit", lambda entry: None)
    resumed: list = []
    client = make_app(resumed)
    url = "/api/requests/r_1/hold"
    assert client.post(url, json={"facility_id": "erk_9"}).status_code == 422
    assert client.post(url, json={"facility_id": "erk_1", "requester_name": "Test Patient"}).status_code == 422
    assert client.post(url, json={"facility_id": "erk_1", "share_phone": True}).status_code == 422
    ok = client.post(url, json={"facility_id": "erk_1", "requester_name": "Test Patient", "consent": True})
    assert ok.status_code == 202 and resumed == ["r_1"]
    assert run.hold_approval["requester_name"] == "Test Patient" and not run.hold_approval["share_phone"]
    assert client.post(url, json={"facility_id": "erk_1"}).status_code == 409
    assert client.post("/api/requests/r_404/hold", json={"facility_id": "erk_1"}).status_code == 409


# --- the hold call's job data --------------------------------------------------------------------

def test_a_simulated_hold_call_carries_the_hold_and_plays_the_hold_persona(monkeypatch) -> None:
    seen: dict = {}

    async def fake_open(lk, s, meta):
        seen["meta"] = meta
        return "room_1"

    async def fake_dispatch(lk, s, room, call_id, persona):
        seen["persona"] = persona

    async def no_log(call_id, timeout_s):
        return None

    monkeypatch.setattr(batch_module, "open_call", fake_open)
    monkeypatch.setattr(batch_module, "dispatch_facility", fake_dispatch)
    monkeypatch.setattr(batch_module, "_wait_for_log", no_log)
    monkeypatch.setattr(batch_module.store, "audit", lambda entry: None)
    monkeypatch.setattr(batch_module.store, "create_call", lambda data, cid: None)
    monkeypatch.setattr(batch_module.store, "update_call", lambda cid, data: None)
    state = BatchState("r_1", NEED, "te", settings(), lk=None, on_event=lambda *a: None,
                       calls=[{"facility_id": "erk_1", "kind": AVAILABILITY, "status": "verified"}])
    hold = {"units": 2, "earlier": {"time": "3:30 pm", "person": "Ravi"}, "requester_name": "Test Patient"}
    call = asyncio.run(run_call(state, FACILITY, "simulated", behaviour=None, stock_hint=2, kind=HOLD, hold=hold))
    assert call["kind"] == HOLD and seen["meta"]["kind"] == HOLD and seen["meta"]["hold"] == hold
    assert seen["meta"]["need"]["units"] == "2"
    assert seen["persona"].behaviour == "hold_agrees"
    assert "rang earlier today" in persona_instructions(seen["persona"])


def test_hold_behaviours_are_never_drawn_for_availability_calls() -> None:
    from backend.persona import assign_behaviours, behaviour_names
    assert "hold_agrees" not in behaviour_names()
    assert "hold_agrees" not in assign_behaviours(50, demo_script=False)
    assert build_persona("X", {"group": "O-", "component": "PRBC"}, "hold_refuses", "te").stock == 0


def test_the_earlier_call_is_named_as_people_say_it() -> None:
    from datetime import datetime, timezone
    from backend.messages import ago
    now = datetime(2026, 12, 5, 11, 0, tzinfo=timezone.utc)
    assert ago("2026-12-05T10:59:30+00:00", now) == "a couple of minutes ago"
    assert ago("2026-12-05T10:55:00+00:00", now) == "about 5 minutes ago"
    assert ago("2026-12-05T10:33:00+00:00", now) == "about 25 minutes ago"
    assert ago("2026-12-05T08:00:00+00:00", now) == "at 1:30 pm"
