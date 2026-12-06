"""The ADK coordinator's tools (build/LLD.md section 6). Thin wrappers over the batch code
(backend/facilities.py, backend/batch.py): the guards sit inside them, not in the prompt.

Each tool takes the request id and returns a small JSON-able dict for the model. Working data
for a request (centres found, hints, ranking, the running batch) is held in `RUNS` in this
process; the request and its calls are also in Firestore.

request_hold and notify_requester run only after the coordinator approves a hold in the console
(POST /api/requests/{id}/hold sets `Run.hold_approval` and resumes the agent's session).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from livekit import api

from backend import store
from backend.batch import BatchState, run_batch, run_with_retry
from backend.facilities import Hint, Ranked, build_batch, find, history, rank, stock_hints
from backend.guardrails import AVAILABILITY, HOLD, can_message
from backend.messages import ago, confirmed, hold_sms, send_sms
from backend.models import Outcome
from backend.settings import get_settings
from backend.sources.eraktkosh import ERaktKosh
from backend.sources.places import Places


@dataclass
class Run:
    """One request's working data while the agent handles it."""

    request_id: str
    need: dict[str, Any]
    lat: float
    lng: float
    language: str
    on_event: Callable[[str, dict[str, Any]], None]
    real: int
    simulated: int
    call_mode: str = "demo"  # backend/judge.py: demo | my_phone | real
    judge_phone: str = ""
    found: list[dict[str, Any]] = field(default_factory=list)
    hints: dict[str, Hint] = field(default_factory=dict)
    ranked: list[Ranked] = field(default_factory=list)
    batch: BatchState | None = None
    batch_task: asyncio.Task | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)
    # The agent's session, kept so a hold approval can resume it (agent/coordinator.py).
    runner: Any = None
    session_id: str = ""
    # Set only by POST /api/requests/{id}/hold: {facility_id, requester_name, requester_phone,
    # share_phone, send_without_hold}.
    hold_approval: dict[str, Any] | None = None
    hold_call: dict[str, Any] | None = None
    messages_sent: int = 0


def availability_call(run: Run, facility_id: str) -> dict[str, Any] | None:
    """The verified call in which this centre said the blood is available, or None."""
    for call in reversed(run.calls):
        if (call["facility_id"] == facility_id and call.get("kind", AVAILABILITY) == AVAILABILITY
                and call.get("verified_outcome") == Outcome.AVAILABLE.value):
            return call
    return None


ANSWERED_BY = {"builder_test_mode": "builder (test mode)", "judge_phone": "the judge, on their own phone (test mode)",
               "real_facility": "the real blood bank (a live enquiry call)", "simulated": "simulated blood bank"}


def answered_by(call: dict[str, Any]) -> str:
    """Who answered the call, in words for the agent and the summary."""
    return ANSWERED_BY.get(call.get("answered_by", ""),
                           "builder (test mode)" if call["mode"] == "real" else "simulated blood bank")


def planned_answerer(run: Run, i: int) -> str:
    """Who will answer the batch's i-th call, before it is placed."""
    if i >= run.real:
        return ANSWERED_BY["simulated"]
    return ANSWERED_BY[{"my_phone": "judge_phone", "real": "real_facility"}.get(run.call_mode, "builder_test_mode")]


RUNS: dict[str, Run] = {}


def _run(request_id: str) -> Run:
    if request_id not in RUNS:
        raise ValueError(f"unknown request {request_id!r}")
    return RUNS[request_id]


async def find_facilities(request_id: str, radius_km: float = 5.0) -> dict:
    """Find licensed blood centres near the request's location that can be called.

    Args:
        request_id: The request being handled.
        radius_km: Search radius in kilometres (start with 5).

    Returns:
        The number of centres found and the nearest ones with their distance.
    """
    run = _run(request_id)
    facilities = await asyncio.to_thread(store.list_facilities)
    run.found = find(facilities, run.lat, run.lng, radius_km)
    return {"count": len(run.found), "radius_km": radius_km,
            "facilities": [{"facility_id": f["id"], "name": f["name"], "distance_km": f["distance_km"],
                            "type": f.get("type", "")} for f in run.found[:10]]}


async def fetch_stock_hints(request_id: str) -> dict:
    """Get e-RaktKosh's published stock for the requested group and component at the centres found.
    These are hints for ranking only: they are never an answer, because the portal can be out of date.

    Args:
        request_id: The request being handled.

    Returns:
        For each centre the portal lists: whether it shows stock, how many units, and how old the figure is.
    """
    run = _run(request_id)
    if not run.found:
        return {"source": "eraktkosh", "hints": [], "note": "call find_facilities first"}
    run.hints = await asyncio.to_thread(stock_hints, run.found, run.need["group"], run.need["component"],
                                        ERaktKosh(), get_settings())
    return {"source": "eraktkosh", "hints": [
        {"facility_id": fid, "available": h.available, "units": h.units,
         "age_min": None if h.age_min is None else round(h.age_min)} for fid, h in run.hints.items()]}


async def rank_facilities(request_id: str) -> dict:
    """Rank the centres found: our own recent confirmations first, then the portal's stock, the type
    of centre and the distance.

    Args:
        request_id: The request being handled.

    Returns:
        The centres in order, each with its score and the reasons for it.
    """
    run = _run(request_id)
    settings = get_settings()
    since = datetime.now(timezone.utc) - timedelta(minutes=settings.raw["ranking"]["fresh_confirm_min"])

    def recent() -> list[dict[str, Any]]:
        query = store.db().collection(store.CALLS).where(filter=store._where("created_at", ">=", since))
        return [doc.to_dict() for doc in query.stream()]

    confirmed, said_no = history(await asyncio.to_thread(recent), run.need["group"], run.need["component"])
    run.ranked = rank(run.found, run.hints, confirmed_at=confirmed, said_no_at=said_no, settings=settings)
    names = {f["id"]: f["name"] for f in run.found}
    top = [{"facility_id": r.facility_id, "name": names[r.facility_id], "score": r.score, "reasons": r.reasons}
           for r in run.ranked[:8]]
    await asyncio.to_thread(store.update_request, request_id, {"ranked": top, "status": "ranked"})
    run.on_event("ranking.updated", {"ranked": top, "hints": {
        fid: {"available": h.available, "units": h.units, "age_min": None if h.age_min is None else round(h.age_min)}
        for fid, h in run.hints.items()}})
    return {"ranked": top}


async def place_calls_batch(request_id: str, facility_ids: list[str]) -> dict:
    """Start one batch of phone calls, all at the same time, to the given centres in ranked order.
    Every call is checked by the dialling guard first. The first calls ring a real phone (the
    builder's test phone, a judge's own phone, or in a judge's real test the blood bank itself) and
    the rest are answered by simulated blood banks.

    Args:
        request_id: The request being handled.
        facility_ids: The centres to call, best first, taken from rank_facilities.

    Returns:
        The calls started (centre, real or simulated) and any centre the guard refused.
    """
    run = _run(request_id)
    if run.batch_task is not None:
        return {"refused": "a batch is already running for this request; wait for its results"}
    by_id = {f["id"]: f for f in run.found}
    ranked = {r.facility_id: r for r in run.ranked}
    unknown = [fid for fid in facility_ids if fid not in by_id or fid not in ranked]
    order = [ranked[fid] for fid in facility_ids if fid in by_id and fid in ranked]
    size = run.real + run.simulated
    places = Places(get_settings().secrets.google_maps_api_key)
    entries = await asyncio.to_thread(build_batch, order, by_id, size, places)
    settings = get_settings()
    s = settings.secrets
    lk = api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret)
    run.batch = BatchState(request_id, run.need, run.language, settings, lk, run.on_event,
                           call_mode=run.call_mode, judge_phone=run.judge_phone)

    async def go() -> list[dict[str, Any]]:
        try:
            return await run_batch(run.batch, entries, real=run.real, simulated=run.simulated, hints=run.hints)
        finally:
            await lk.aclose()

    run.batch_task = asyncio.create_task(go())
    await asyncio.to_thread(store.update_request, request_id, {"status": "calling"})
    planned = [{"facility_id": e["facility"]["id"], "name": e["facility"]["name"],
                "answered_by": planned_answerer(run, i)}
               for i, e in enumerate(entries[:size])]
    return {"started": planned, "not_called": [{"facility_id": fid, "reason": "not among the centres found"}
                                               for fid in unknown]}


async def wait_for_results(request_id: str, timeout_s: int = 360) -> dict:
    """Wait for the batch's calls to finish and be verified, then return what each centre said.
    Only facts confirmed against the call transcript are returned as facts.

    Args:
        request_id: The request being handled.
        timeout_s: The longest to wait, in seconds.

    Returns:
        Whether every call finished, how many centres confirmed, and each call's verified outcome.
    """
    run = _run(request_id)
    if run.batch_task is None:
        return {"done": True, "confirmed": 0, "outcomes": [], "note": "no batch was started"}
    try:
        run.calls = await asyncio.wait_for(asyncio.shield(run.batch_task), timeout=timeout_s)
        done = True
    except TimeoutError:
        run.calls, done = list(run.batch.calls), False
    outcomes = []
    for call in run.calls:
        verified = call.get("outcome") or {}
        facts = [{"name": f["name"], "value": f["value"], "quote": f["quote"]}
                 for f in verified.get("facts", []) if f.get("confirmed")]
        outcomes.append({"facility_id": call["facility_id"], "name": call["facility_name"],
                         "answered_by": answered_by(call), "status": call["status"], "outcome": call.get("verified_outcome"),
                         "confirmed_facts": facts})
    confirmed = run.batch.confirmed if run.batch else 0
    status = "results_ready" if confirmed else ("no_result" if done else "calling")
    await asyncio.to_thread(store.update_request, request_id, {"status": status, "confirmed": confirmed})
    return {"done": done, "confirmed": confirmed, "outcomes": outcomes}


async def request_hold(request_id: str, facility_id: str) -> dict:
    """Phone the centre again and ask it to keep the units aside for the patient. Works only for the
    centre the coordinator approved a hold at, and only if that centre confirmed the blood is available.
    The call goes the same way as the earlier one (the builder in test mode, or a simulated blood bank).

    Args:
        request_id: The request being handled.
        facility_id: The centre the coordinator approved the hold at.

    Returns:
        The hold call's verified outcome (hold_confirmed, hold_refused, ...) and its confirmed facts.
    """
    run = _run(request_id)
    if run.call_mode == "real":
        return {"refused": "no hold calls to real blood banks in a test: no patient is waiting"}
    approval = run.hold_approval
    if not approval or approval["facility_id"] != facility_id:
        return {"refused": "the coordinator has not approved a hold at this centre"}
    if approval.get("send_without_hold"):
        return {"refused": "the coordinator chose to send the details without a hold call; use notify_requester"}
    if run.hold_call is not None:
        return _hold_result(run.hold_call, note="the hold call was already made")
    earlier = availability_call(run, facility_id)
    facility = next((f for f in run.found if f["id"] == facility_id), None)
    if earlier is None or facility is None or run.batch is None:
        return {"refused": "this centre has not confirmed the blood is available on a call"}
    settings = get_settings()
    said_units = confirmed(earlier, "units")
    units = run.need["units"]
    if said_units.isdigit() and int(said_units) > 0:
        units = min(units, int(said_units))
    hold = {"units": units, "earlier": {"time": ago(earlier.get("queued_at")),
                                        "person": confirmed(earlier, "contact_person")},
            "requester_name": approval.get("requester_name") or ""}
    if approval.get("share_phone") and approval.get("requester_phone"):
        hold["requester_phone"] = approval["requester_phone"]
    mode = earlier["mode"]
    behaviour = None if mode == "real" else settings.raw["demo"].get("hold_behaviour", "hold_agrees")
    s = settings.secrets
    lk = api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret)
    run.batch.lk = lk
    run.on_event("hold.status", {"facility_id": facility_id, "facility": facility["name"], "status": "calling",
                                 "units": units, "answered_by": answered_by(earlier)})
    await asyncio.to_thread(store.update_request, request_id, {"status": "hold_requested"})
    try:
        calls = await run_with_retry(run.batch, facility, mode, behaviour=behaviour, stock_hint=units,
                                     kind=HOLD, hold=hold)
    finally:
        await lk.aclose()
    if not calls:
        refused = "the dialling guard refused the hold call"
        run.on_event("hold.status", {"facility_id": facility_id, "facility": facility["name"], "status": "refused",
                                     "reason": refused})
        return {"refused": refused}
    run.hold_call = calls[-1]
    run.calls.extend(calls)
    held = run.hold_call.get("verified_outcome") == Outcome.HOLD_CONFIRMED.value
    await asyncio.to_thread(store.update_request, request_id, {"status": "held" if held else "results_ready"})
    run.on_event("hold.status", {"facility_id": facility_id, "facility": facility["name"], "call_id": run.hold_call["id"],
                                 "status": "held" if held else "not_held",
                                 "outcome": run.hold_call.get("verified_outcome") or run.hold_call["status"]})
    return _hold_result(run.hold_call)


def _hold_result(call: dict[str, Any], note: str = "") -> dict:
    verified = call.get("outcome") or {}
    result = {"status": call["status"], "outcome": call.get("verified_outcome"), "answered_by": answered_by(call),
              "confirmed_facts": [{"name": f["name"], "value": f["value"], "quote": f["quote"]}
                                  for f in verified.get("facts", []) if f.get("confirmed")]}
    return result | ({"note": note} if note else {})


async def notify_requester(request_id: str, facility_id: str) -> dict:
    """Send the requester an SMS with the centre's name, address, map link, what was confirmed and
    what to bring. The text is written from confirmed facts only. Works only after the hold at this
    centre was confirmed on a call, or when the coordinator chose to send the details without a hold.

    Args:
        request_id: The request being handled.
        facility_id: The centre the coordinator approved.

    Returns:
        Whether the SMS was sent, to which (masked) phone, and its text.
    """
    run = _run(request_id)
    approval = run.hold_approval
    if not approval or approval["facility_id"] != facility_id:
        return {"refused": "the coordinator has not approved this centre"}
    without_hold = bool(approval.get("send_without_hold"))
    held = run.hold_call is not None and run.hold_call.get("verified_outcome") == Outcome.HOLD_CONFIRMED.value
    if not (held or without_hold):
        return {"refused": "the hold was not confirmed on a call, so there is nothing to send"}
    earlier = availability_call(run, facility_id)
    facility = next((f for f in run.found if f["id"] == facility_id), None)
    if earlier is None or facility is None:
        return {"refused": "this centre has not confirmed the blood is available on a call"}
    settings = get_settings()
    body = hold_sms(facility, run.need, availability=earlier, hold_call=run.hold_call if held else None,
                    settings=settings, patient=approval.get("requester_name") or "")
    decision = can_message(request_messages=run.messages_sent, settings=settings)
    await asyncio.to_thread(store.audit, decision.audit_entry(request_id, facility_id))
    if not decision.allowed:
        run.on_event("sms.sent", {"facility_id": facility_id, "status": "refused", "reason": decision.reason,
                                  "body": body})
        return {"sent": False, "refused": decision.reason}
    run.messages_sent += 1
    masked = f"{decision.send_to[:-4]}****"
    if decision.preview_only:
        result = {"status": "preview", "note": "SMS sending is off (config messages.sms_enabled); shown in the console"}
    else:
        result = await asyncio.to_thread(send_sms, decision.send_to, body, settings)
    sent = result["status"] not in ("failed", "preview")
    if sent:
        await asyncio.to_thread(store.update_request, request_id, {"status": "notified"})
    run.on_event("sms.sent", {"facility_id": facility_id, "to_masked": masked, "body": body,
                              "answered_by": answered_by(run.hold_call or earlier), **result})
    return {"sent": sent, "to": masked, "status": result["status"], "error": result.get("error", ""), "text": body}


TOOLS = [find_facilities, fetch_stock_hints, rank_facilities, place_calls_batch, wait_for_results,
         request_hold, notify_requester]
