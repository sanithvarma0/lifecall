"""The console's API (build/LLD.md section 10). Listen live comes later.

    POST /api/requests/parse     voice (multipart "audio") or {"text"} -> parsed request, area geocoded
    GET  /api/locate             a device location (lat, lng) or a typed area (q) -> point, area name,
                                 and whether it is inside the prototype's region
    POST /api/intake             a voice intake: a LiveKit room with LifeCall's intake agent in it, and
                                 a token for the browser to join it
    POST /api/requests           a confirmed request -> request_id; starts the ADK agent run (call_mode:
                                 demo, my_phone or real; backend/judge.py)
    GET  /api/requests/{id}      snapshot: request, ranking, calls and their verified outcomes
    POST /api/requests/{id}/hold approve a hold at a centre that confirmed; resumes the agent
    GET  /api/facilities         centres with map pins and our latest outcome for a need
    GET  /api/mode               test mode; POST switches it, only with TEST_MODE_PIN
    GET  /api/safeguards         the live rules behind the Safeguards screen, and the latest audit entries
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from livekit import api as lkapi
from pydantic import BaseModel, Field

from backend import judge, store
from backend.facilities import GEOCODED
from backend.intake import IntakeResult, locate, parse
from backend.sources.eraktkosh import COMPONENT_CODES, GROUP_CODES
from backend.sources.places import HYDERABAD, MAX_KM_FROM_CITY, Places, haversine_km

log = logging.getLogger("lifecall.api")
router = APIRouter()


@router.post("/api/requests/parse")
async def parse_request(request: Request) -> IntakeResult:
    settings = request.app.state.settings
    if request.headers.get("content-type", "").startswith("multipart/"):
        form = await request.form()
        upload = form.get("audio")
        if upload is None:
            raise HTTPException(status_code=422, detail="send the recording as form field 'audio'")
        audio = await upload.read()
        mime = (upload.content_type or "audio/webm").split(";")[0]
        result = await asyncio.to_thread(parse, audio=audio, mime_type=mime, settings=settings)
    else:
        body = await request.json()
        if not str(body.get("text", "")).strip():
            raise HTTPException(status_code=422, detail="send {'text': ...} or a recording")
        result = await asyncio.to_thread(parse, text=body["text"], settings=settings)
    places = Places(settings.secrets.google_maps_api_key)
    return await asyncio.to_thread(locate, result, places)


class Located(BaseModel):
    lat: float
    lng: float
    place_name: str | None
    inside: bool
    km_from_city: float


@router.get("/api/locate")
async def locate_point(request: Request, lat: float | None = None, lng: float | None = None,
                       q: str | None = None) -> Located:
    """Where the requester is, for the console's location card. A device location is rounded to
    about 100 m (enough for a 5 km search, less to keep) and named only when it is inside the
    region: a point outside is not sent on to Google. A typed area is found the way the intake
    finds one, with no model call."""
    places = Places(request.app.state.settings.secrets.google_maps_api_key)
    if q is not None:
        if not q.strip():
            raise HTTPException(status_code=422, detail="type an area")
        found = await asyncio.to_thread(places.search, f"{q.strip()[:80]}, Hyderabad")
        for place in found:
            loc = place.get("location") or {}
            point = (loc.get("latitude"), loc.get("longitude"))
            if None not in point and haversine_km(point, HYDERABAD) <= MAX_KM_FROM_CITY:
                return Located(lat=round(point[0], 5), lng=round(point[1], 5),
                               place_name=(place.get("displayName") or {}).get("text") or q.strip(),
                               inside=True, km_from_city=round(haversine_km(point, HYDERABAD), 1))
        raise HTTPException(status_code=404, detail="not found near Hyderabad")
    if lat is None or lng is None or not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise HTTPException(status_code=422, detail="send lat and lng, or q")
    point = (round(lat, 3), round(lng, 3))
    km = haversine_km(point, HYDERABAD)
    inside = km <= MAX_KM_FROM_CITY
    name = None
    if inside:
        try:
            name = await asyncio.to_thread(places.area_name, *point)
        except Exception:  # noqa: BLE001  (the card says "your location" without a name)
            log.warning("area name lookup failed", exc_info=True)
    return Located(lat=point[0], lng=point[1], place_name=name, inside=inside, km_from_city=round(km, 1))


class IntakeStart(BaseModel):
    area: str | None = Field(default=None, max_length=80)


@router.post("/api/intake", status_code=201)
async def start_intake(body: IntakeStart, request: Request) -> dict[str, str]:
    """Open a voice intake: a room, LifeCall's intake agent dispatched into it, and a short-lived
    token for this browser to join it. The agent can only fill the request; it cannot dial. A few
    at once across all visitors, so the public console cannot run up model sessions."""
    settings = request.app.state.settings
    limits = settings.raw["intake"]
    s = settings.secrets
    if not (s.livekit_url and s.livekit_api_key and s.livekit_api_secret):
        raise HTTPException(status_code=503, detail="voice is not set up on this server")
    lk = lkapi.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret)
    try:
        rooms = await lk.room.list_rooms(lkapi.ListRoomsRequest())
        if sum(r.name.startswith("intake-") for r in rooms.rooms) >= int(limits["max_open"]):
            raise HTTPException(status_code=429, detail="LifeCall is talking with others right now; type the request, or try again in a minute")
        room = f"intake-{secrets.token_hex(4)}"
        await lk.room.create_room(lkapi.CreateRoomRequest(name=room, empty_timeout=int(limits["join_wait_s"]) + 30,
                                                          departure_timeout=20, max_participants=2))
        await lk.agent_dispatch.create_dispatch(lkapi.CreateAgentDispatchRequest(
            agent_name=settings.intake_agent_name, room=room, metadata=json.dumps({"area": body.area})))
    finally:
        await lk.aclose()
    token = (lkapi.AccessToken(s.livekit_api_key, s.livekit_api_secret)
             .with_identity(f"person-{secrets.token_hex(4)}").with_name("You")
             .with_grants(lkapi.VideoGrants(room_join=True, room=room, can_publish=True, can_subscribe=True,
                                            can_publish_data=False))
             .with_ttl(timedelta(minutes=int(limits["token_minutes"]))).to_jwt())
    log.info("intake %s opened", room)
    return {"url": s.livekit_url, "token": token, "room": room}


class ConfirmedRequest(BaseModel):
    """The request after the coordinator confirmed the read-back."""

    group: str
    component: str
    units: int = Field(ge=1, le=20)
    area_text: str
    lat: float
    lng: float
    urgency: Literal["now", "today"] = "now"
    language: Literal["te", "hi", "en"] = "te"
    transcript: str = ""
    # Development only: this request's mix of calls, at most config.yaml's batch (real_calls,
    # simulated_calls). Leave out to use the config, as the console does.
    real_calls: int | None = Field(default=None, ge=0)
    simulated_calls: int | None = Field(default=None, ge=0)
    # A judge's test mode (backend/judge.py), with site-wide daily caps.
    call_mode: Literal["demo", "my_phone", "real"] = "demo"
    judge_phone: str = Field(default="", max_length=20)
    judge_phone_e164: str = Field(default="", exclude=True)  # set by the API, never by the console


@router.post("/api/requests", status_code=201)
async def create_request(body: ConfirmedRequest, request: Request) -> dict[str, str]:
    if body.group not in GROUP_CODES or body.component not in COMPONENT_CODES:
        raise HTTPException(status_code=422, detail="unknown blood group or component")
    settings = request.app.state.settings
    try:
        body.judge_phone_e164 = judge.admit(body.call_mode, body.judge_phone, settings)
    except judge.Refused as exc:
        await asyncio.to_thread(store.audit, {"action": "judge_mode", "allowed": False, "mode": body.call_mode,
                                              "reason": str(exc)})
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if body.call_mode != "demo":
        await asyncio.to_thread(store.audit, {"action": "judge_mode", "allowed": True, "mode": body.call_mode})
    need = {"group": body.group, "component": body.component, "units": body.units}
    request_id = await asyncio.to_thread(store.create_request, {
        "need": need, "area_text": body.area_text, "lat": body.lat, "lng": body.lng, "urgency": body.urgency,
        "start_language": body.language, "transcript": body.transcript, "status": "confirmed",
        "call_mode": body.call_mode})
    bus = request.app.state.bus
    bus.publish(request_id, "request.updated", {"status": "confirmed", "need": need, "area": body.area_text})
    request.app.state.start_run(request.app, request_id, need, body)
    return {"request_id": request_id}


@router.get("/api/requests/{request_id}")
async def get_request(request_id: str) -> dict[str, Any]:
    found = await asyncio.to_thread(store.get_request, request_id)
    if found is None:
        raise HTTPException(status_code=404, detail="no such request")
    calls = await asyncio.to_thread(store.list_calls, request_id)
    return {"request": found, "calls": sorted(calls, key=lambda c: str(c.get("created_at", "")))}


@router.get("/api/facilities")
async def facilities(request: Request, group: str | None = None, component: str | None = None) -> dict[str, Any]:
    """Centres for the map. With a need, each carries our latest verified outcome for it from the
    last `availability.ttl_min` minutes, labelled real or simulated."""
    settings = request.app.state.settings
    rows = await asyncio.to_thread(store.list_facilities)
    latest: dict[str, dict[str, Any]] = {}
    if group and component:
        since = datetime.now(timezone.utc) - timedelta(minutes=settings.raw["availability"]["ttl_min"])

        def recent() -> list[dict[str, Any]]:
            query = store.db().collection(store.CALLS).where(filter=store._where("created_at", ">=", since))
            return [doc.to_dict() for doc in query.stream()]

        for call in await asyncio.to_thread(recent):
            if call.get("kind", "blood_bank_availability") != "blood_bank_availability":
                continue  # the map shows availability; hold calls are not an availability answer
            if call.get("group") != group or call.get("component") != component or not call.get("verified_outcome"):
                continue
            at = call.get("updated_at") or call.get("created_at")
            old = latest.get(call["facility_id"])
            if old is None or at > old["at"]:
                latest[call["facility_id"]] = {"outcome": call["verified_outcome"], "at": at,
                                               "simulated": call.get("mode") == "simulated",
                                               "summary": call.get("summary", "")}
    pins = [{"id": f["id"], "name": f["name"], "lat": f["lat"], "lng": f["lng"], "type": f.get("type"),
             "district": f.get("district"), "latest": latest.get(f["id"])}
            for f in rows if f.get("geo_status") in GEOCODED and f.get("lat") is not None]
    return {"facilities": pins}


class HoldApproval(BaseModel):
    """The coordinator's approval of a hold (LLD section 10). The patient's name is shared on the
    hold call only with the family's consent; the family's number only if share_phone is ticked."""

    facility_id: str
    requester_name: str = Field(default="", max_length=60)
    consent: bool = False
    requester_phone: str = Field(default="", max_length=20)
    share_phone: bool = False
    send_without_hold: bool = False


@router.post("/api/requests/{request_id}/hold", status_code=202)
async def approve_hold(request_id: str, body: HoldApproval, request: Request) -> dict[str, Any]:
    from agent.tools import RUNS, availability_call

    run = RUNS.get(request_id)
    if run is None:
        raise HTTPException(status_code=409, detail="this request's agent session has ended; start a new request")
    if request_id in request.app.state.runs:
        raise HTTPException(status_code=409, detail="the agent is still working on this request")
    if run.hold_approval is not None:
        raise HTTPException(status_code=409, detail="a hold was already approved for this request")
    if run.call_mode == "real" and not body.send_without_hold:
        raise HTTPException(status_code=409, detail="no hold calls to real blood banks in a test: no patient is waiting")
    if availability_call(run, body.facility_id) is None:
        raise HTTPException(status_code=422, detail="this centre has not confirmed the blood is available on a call")
    if body.requester_name.strip() and not body.consent:
        raise HTTPException(status_code=422, detail="the patient's name is shared only with the family's consent")
    if body.share_phone and not body.requester_phone.strip():
        raise HTTPException(status_code=422, detail="give the family's number to share it")
    run.hold_approval = {"facility_id": body.facility_id, "requester_name": body.requester_name.strip(),
                         "requester_phone": body.requester_phone.strip(), "share_phone": body.share_phone,
                         "send_without_hold": body.send_without_hold}
    await asyncio.to_thread(store.update_request, request_id, {"hold_approved_facility": body.facility_id})
    await asyncio.to_thread(store.audit, {
        "action": "hold_approved", "request_id": request_id, "facility_id": body.facility_id,
        "name_given": bool(body.requester_name.strip()), "share_phone": body.share_phone,
        "send_without_hold": body.send_without_hold})
    request.app.state.bus.publish(request_id, "hold.status", {
        "facility_id": body.facility_id, "status": "approved", "send_without_hold": body.send_without_hold})
    request.app.state.resume_run(request.app, request_id)
    return {"request_id": request_id, "facility_id": body.facility_id, "status": "approved"}


class ModeChange(BaseModel):
    test_mode: bool
    pin: str


@router.get("/api/mode")
async def get_mode(request: Request) -> dict[str, Any]:
    settings = request.app.state.settings
    return {"test_mode": settings.test_mode, "switch_locked": not settings.test_mode_pin}


@router.post("/api/mode")
async def set_mode(body: ModeChange, request: Request) -> dict[str, Any]:
    """Switching needs TEST_MODE_PIN. Even with test mode off, this prototype dials no real
    facility: can_dial refuses every call."""
    settings = request.app.state.settings
    if not settings.test_mode_pin:
        raise HTTPException(status_code=403, detail="the test-mode switch is locked: TEST_MODE_PIN is not set")
    if body.pin != settings.test_mode_pin:
        await asyncio.to_thread(store.audit, {"action": "mode_switch", "allowed": False, "reason": "wrong PIN"})
        raise HTTPException(status_code=403, detail="wrong PIN")
    settings.test_mode = body.test_mode
    await asyncio.to_thread(store.audit, {"action": "mode_switch", "allowed": True, "test_mode": body.test_mode})
    return {"test_mode": settings.test_mode}


# Audit fields the console may show: no phone numbers, not even masked ones.
AUDIT_FIELDS = ("action", "allowed", "reason", "mode", "kind", "answered_by", "preview_only", "test_mode")


@router.get("/api/safeguards")
async def safeguards(request: Request) -> dict[str, Any]:
    """The live rules behind the console's Safeguards screen (BUILD_PLAN 1.0), read from the running
    settings and data rather than written into the page, and the latest audit entries."""
    settings = request.app.state.settings
    raw = settings.raw
    facilities = await asyncio.to_thread(store.list_facilities)
    callable_ = [f for f in facilities if f.get("source") == "eraktkosh" and not f.get("do_not_call")]
    names = {f["id"]: f.get("name", f["id"]) for f in facilities}
    try:
        entries = await asyncio.to_thread(store.recent_audit, 12)
    except Exception:  # noqa: BLE001  (the rules still show without the log)
        log.warning("audit log unavailable", exc_info=True)
        entries = []
    audit = [{**{k: e[k] for k in AUDIT_FIELDS if k in e},
              "facility": names.get(e.get("facility_id", ""), e.get("facility_id", "")),
              "at": e["created_at"].isoformat() if hasattr(e.get("created_at"), "isoformat") else ""}
             for e in entries]
    return {
        "test_mode": settings.test_mode,
        "switch_locked": not settings.test_mode_pin,
        "real_calls": raw["batch"]["real_calls"],
        "simulated_calls": raw["batch"]["simulated_calls"],
        "max_calls_per_request": settings.calls.max_per_request,
        "allow_list": len(callable_),
        "sms_enabled": bool((raw.get("messages") or {}).get("sms_enabled", False)),
        "max_sms_per_request": int((raw.get("messages") or {}).get("max_per_request", 2)),
        "answer_expiry_min": raw["availability"]["ttl_min"],
        "keep_days": {name: keep.days for name, keep in store.KEEP.items()},
        "call_log_files_days": int((raw.get("retention") or {}).get("call_log_files_days", 0)),
        "judge": judge.rules(settings),
        "audit": audit,
    }
