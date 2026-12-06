"""Placing a batch of calls in parallel (build/LLD.md section 5.2, HLD sections 5 and 6).

One asyncio task per call. The first `real` calls of the batch ring the builder's test
phones (one free phone each); the rest are simulated blood banks. Every call goes through
`can_dial` first, and every decision is audited. Call states (HLD 5.2), in Firestore `calls`:

    queued -> dialling -> in_progress -> ended -> verifying -> verified
                 `-> no_answer / busy / failed

When a call ends it is verified (backend/verifier.py) and its outcome stored. Stop rule: once
`stop_after_confirmed` centres have confirmed, no new call or retry starts; running calls
finish. A no-answer or busy call is retried once after `retry_after_s`, before the stop rule.

Until the API lands (S4), the batch runs on the VM next to the workers and learns that a call
has ended from the caller's call log file (data/calls/<call_id>.json).
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from dataclasses import dataclass, field
from typing import Any, Callable

from google.protobuf.duration_pb2 import Duration
from livekit import api

from backend import store
from backend.calls import dispatch_facility, open_call
from backend.guardrails import AVAILABILITY, HOLD, RETRYABLE, can_dial
from backend.models import Outcome
from backend.persona import assign_behaviours, build_persona
from backend.settings import ROOT, Settings
from backend.verifier import verify_call

CALL_LOG_DIR = ROOT / "data" / "calls"
LOG_POLL_S = 2.0
TEST_CHECK = "blood_bank_test_check"  # voice/kinds.yaml: a real blood bank in a judged test
# Phones ringing right now across every request (number -> answered_by): the judge's phone and
# real blood banks are shared by requests, and real blood-bank calls are capped site-wide.
LIVE_LINES: dict[str, str] = {}


def spoken_need(need: dict[str, Any], settings: Settings) -> dict[str, str]:
    """The need as the caller says it ("O negative", "packed red blood cells")."""
    labels = settings.raw["labels"]
    return {"group": labels["groups"].get(need["group"], need["group"]),
            "component": labels["components"].get(need["component"], need["component"]),
            "units": str(need["units"])}


PHONE_NAMES = {"builder_test_mode": "{name} (answered by builder, test mode)",
               "judge_phone": "{name} (answered by the judge, test mode)",
               "real_facility": "{name}"}


def sip_failure(exc: Exception) -> str:
    """no_answer, busy or failed, from LiveKit's error for a SIP call that was not answered."""
    text = f"{exc} {getattr(exc, 'metadata', '')}".lower()
    if "486" in text or "busy" in text:
        return "busy"
    if any(k in text for k in ("480", "408", "487", "timeout", "no answer", "not answered", "unavailable")):
        return "no_answer"
    return "failed"


@dataclass
class BatchState:
    request_id: str
    need: dict[str, Any]
    language: str
    settings: Settings
    lk: api.LiveKitAPI
    on_event: Callable[[str, dict[str, Any]], None]
    lines_in_use: set[str] = field(default_factory=set)
    call_mode: str = "demo"  # backend/judge.py: demo | my_phone | real
    judge_phone: str = ""
    confirmed: int = 0
    calls: list[dict[str, Any]] = field(default_factory=list)

    @property
    def stopped(self) -> bool:
        return self.confirmed >= self.settings.raw["batch"]["stop_after_confirmed"]


async def _wait_for_log(call_id: str, timeout_s: float) -> dict[str, Any] | None:
    path = CALL_LOG_DIR / f"{call_id}.json"
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if path.exists():
            await asyncio.sleep(1.0)  # let the worker finish writing
            return json.loads(path.read_text(encoding="utf-8"))
        await asyncio.sleep(LOG_POLL_S)
    return None


async def _set(state: BatchState, call: dict[str, Any], status: str, **fields: Any) -> None:
    call["status"] = status
    call.update(fields)
    await asyncio.to_thread(store.update_call, call["id"], {"status": status, **fields})
    state.on_event("call.status", {"call_id": call["id"], "facility_id": call["facility_id"],
                                   "facility": call["facility_name"], "status": status,
                                   **{k: v for k, v in fields.items() if k != "outcome"}})


async def run_call(state: BatchState, facility: dict[str, Any], mode: str, *, behaviour: str | None,
                   stock_hint: int | None, attempt: int = 1, kind: str = AVAILABILITY,
                   hold: dict[str, Any] | None = None, phone: str = "") -> dict[str, Any] | None:
    """One call, from can_dial to its verified outcome. Returns the call record (None if refused).

    `kind` is the call type (voice/kinds.yaml). A hold call (S6) carries `hold`: the units to keep
    aside, the earlier call, and the patient's name and family's number only if the coordinator
    gave them (LLD 5.1)."""
    s = state.settings
    decision = can_dial(facility, mode, request_calls=state.calls,
                        lines_in_use=state.lines_in_use | set(LIVE_LINES), settings=s, kind=kind,
                        call_mode=state.call_mode, judge_phone=state.judge_phone,
                        facility_phone=phone or facility.get("erk_phone") or "",
                        live_real=sum(v == "real_facility" for v in LIVE_LINES.values()))
    if decision.dial_to:  # taken before any await, so two calls can never take the same line
        state.lines_in_use.add(decision.dial_to)
        LIVE_LINES[decision.dial_to] = decision.answered_by
    await asyncio.to_thread(store.audit, decision.audit_entry(facility["id"], state.request_id, mode))
    if not decision.allowed:
        state.on_event("call.refused", {"facility": facility["name"], "reason": decision.reason})
        return None

    call_id = store.new_id("c")
    call = {"id": call_id, "request_id": state.request_id, "facility_id": facility["id"], "kind": kind,
            "facility_name": facility["name"], "mode": mode, "answered_by": decision.answered_by,
            "behaviour": behaviour, "attempt": attempt, "language": state.language,
            "group": state.need["group"], "component": state.need["component"], "status": "queued",
            "queued_at": datetime.now(timezone.utc).isoformat()}
    state.calls.append(call)
    await asyncio.to_thread(store.create_call, dict(call), call_id)
    state.on_event("call.queued", {"call_id": call_id, "facility_id": facility["id"], "facility": facility["name"],
                                   "mode": mode, "kind": kind,
                                   "answered_by": decision.answered_by, "behaviour": behaviour})
    need = dict(state.need, units=hold["units"]) if hold else state.need
    real_facility = decision.answered_by == "real_facility"
    meta = {"call_id": call_id, "request_id": state.request_id, "kind": TEST_CHECK if real_facility else kind,
            "language": state.language, "facility": {"name": facility["name"], "area": facility.get("district", "")},
            "need": spoken_need(need, s), "hold": hold, "simulated": mode == "simulated", "behaviour": behaviour,
            "time_cap_s": s.calls.time_cap_s}
    room = ""
    try:
        await _set(state, call, "dialling")
        room = await open_call(state.lk, s, meta)
        if mode == "real":
            try:
                await state.lk.sip.create_sip_participant(api.CreateSIPParticipantRequest(
                    sip_trunk_id=s.secrets.livekit_sip_outbound_trunk_id, sip_call_to=decision.dial_to,
                    room_name=room, participant_identity="phone",
                    participant_name=PHONE_NAMES[decision.answered_by].format(name=facility["name"]),
                    wait_until_answered=True, play_dialtone=False,
                    ringing_timeout=Duration(seconds=s.calls.ring_timeout_s)))
            except Exception as exc:  # noqa: BLE001  (not answered: busy, no answer, failed)
                await _set(state, call, sip_failure(exc), detail=str(exc)[:200])
                await state.lk.room.delete_room(api.DeleteRoomRequest(room=room))
                return call
        else:
            default = "hold_agrees" if kind == HOLD else "as_portal"
            persona = build_persona(facility["name"], spoken_need(need, s), behaviour or default,
                                    state.language, area=facility.get("district", ""), stock_hint=stock_hint)
            await dispatch_facility(state.lk, s, room, call_id, persona)
        await _set(state, call, "in_progress")
        log = await _wait_for_log(call_id, s.calls.time_cap_s + 120)
        if log is None:
            await _set(state, call, "failed", detail="no call log from the caller worker")
            return call
        if real_facility and (log.get("result") or {}).get("do_not_call"):
            # A real blood bank asked not to be called again: never dialled again (can_dial).
            await asyncio.to_thread(store.upsert_facilities, [(facility["id"], {"do_not_call": True})])
            await asyncio.to_thread(store.audit, {"action": "do_not_call", "facility_id": facility["id"],
                                                  "request_id": state.request_id})
        events = [e["event"] for e in log.get("events", [])]
        if "nobody_joined" in events or "not_answered" in events:
            await _set(state, call, "no_answer")
            return call
        await _set(state, call, "verifying")
        outcome = await asyncio.to_thread(verify_call, log, None, s)
        if outcome.outcome == Outcome.AVAILABLE:
            state.confirmed += 1
        await _set(state, call, "verified", outcome=outcome.model_dump(mode="json"), summary=outcome.summary_en,
                   verified_outcome=outcome.outcome.value, verified_at=datetime.now(timezone.utc).isoformat())
        simulated = mode == "simulated"
        state.on_event("call.outcome", {
            "call_id": call_id, "facility_id": facility["id"], "facility": facility["name"], "kind": kind,
            "answered_by": decision.answered_by, "simulated": simulated, "behaviour": behaviour,
            "outcome": outcome.outcome.value, "summary": outcome.summary_en,
            "facts": [{"name": f.name, "value": f.value, "quote": f.quote, "line_no": f.line_no}
                      for f in outcome.facts if f.confirmed],
            "not_confirmed": [f.name for f in outcome.facts if not f.confirmed]})
        if kind == HOLD:
            return call  # the map shows availability; a hold is shown on the result card
        state.on_event("map.pin", {"call_id": call_id, "facility_id": facility["id"], "name": facility["name"],
                                   "lat": facility.get("lat"), "lng": facility.get("lng"),
                                   "outcome": outcome.outcome.value, "simulated": simulated})
        return call
    except Exception as exc:  # noqa: BLE001  (one call failing must not stop the batch)
        await _set(state, call, "failed", detail=f"{type(exc).__name__}: {exc}"[:200])
        return call
    finally:
        state.lines_in_use.discard(decision.dial_to)
        LIVE_LINES.pop(decision.dial_to, None)


async def run_with_retry(state: BatchState, facility: dict[str, Any], mode: str, *, behaviour: str | None,
                         stock_hint: int | None, kind: str = AVAILABILITY,
                         hold: dict[str, Any] | None = None, phone: str = "") -> list[dict[str, Any]]:
    """A call, and its single retry after no answer or busy. An availability call is not retried
    once the stop rule has fired; a hold call is (the stop rule is about finding centres)."""
    done = []
    call = await run_call(state, facility, mode, behaviour=behaviour, stock_hint=stock_hint, kind=kind, hold=hold,
                          phone=phone)
    if call:
        done.append(call)

    def go_on() -> bool:
        return kind == HOLD or not state.stopped

    if call and call["status"] in RETRYABLE and go_on():
        state.on_event("call.retry_scheduled", {"facility": facility["name"],
                                                "in_s": state.settings.calls.retry_after_s})
        await asyncio.sleep(state.settings.calls.retry_after_s)
        if go_on():
            retry = await run_call(state, facility, mode, behaviour=behaviour, stock_hint=stock_hint, attempt=2,
                                   kind=kind, hold=hold, phone=phone)
            if retry:
                done.append(retry)
    return done


async def run_batch(state: BatchState, entries: list[dict[str, Any]], *, real: int, simulated: int,
                    hints: dict[str, Any] | None = None, demo_script: bool = True) -> list[dict[str, Any]]:
    """Start the batch's calls together and wait for all of them (and their retries)."""
    hints = hints or {}
    chosen = entries[: real + simulated]
    behaviours = assign_behaviours(max(0, len(chosen) - real), demo_script=demo_script)
    tasks = []
    for i, entry in enumerate(chosen):
        facility = entry["facility"]
        mode = "real" if i < real else "simulated"
        behaviour = None if mode == "real" else behaviours[i - real]
        hint = hints.get(facility["id"])
        tasks.append(run_with_retry(state, facility, mode, behaviour=behaviour,
                                    stock_hint=getattr(hint, "units", None), phone=entry.get("phone", "")))
    results = await asyncio.gather(*tasks)
    return [call for group in results for call in group]
