"""The console's API (build/LLD.md section 10). Hold (S6) and Listen live (S5) come later.

    POST /api/requests/parse     voice (multipart "audio") or {"text"} -> parsed request, area geocoded
    POST /api/requests           a confirmed request -> request_id; starts the ADK agent run
    GET  /api/requests/{id}      snapshot: request, ranking, calls and their verified outcomes
    GET  /api/facilities         centres with map pins and our latest outcome for a need
    GET  /api/mode               test mode; POST switches it, only with TEST_MODE_PIN
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from backend import store
from backend.facilities import GEOCODED
from backend.intake import IntakeResult, locate, parse
from backend.sources.eraktkosh import COMPONENT_CODES, GROUP_CODES
from backend.sources.places import Places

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


@router.post("/api/requests", status_code=201)
async def create_request(body: ConfirmedRequest, request: Request) -> dict[str, str]:
    if body.group not in GROUP_CODES or body.component not in COMPONENT_CODES:
        raise HTTPException(status_code=422, detail="unknown blood group or component")
    need = {"group": body.group, "component": body.component, "units": body.units}
    request_id = await asyncio.to_thread(store.create_request, {
        "need": need, "area_text": body.area_text, "lat": body.lat, "lng": body.lng, "urgency": body.urgency,
        "start_language": body.language, "transcript": body.transcript, "status": "confirmed"})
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
