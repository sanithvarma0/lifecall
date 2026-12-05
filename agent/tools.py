"""The ADK coordinator's tools (build/LLD.md section 6). Thin wrappers over the batch code
(backend/facilities.py, backend/batch.py): the guards sit inside them, not in the prompt.

Each tool takes the request id and returns a small JSON-able dict for the model. Working data
for a request (centres found, hints, ranking, the running batch) is held in `RUNS` in this
process; the request and its calls are also in Firestore.

Hold and SMS tools (request_hold, notify_requester) arrive with S6.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from livekit import api

from backend import store
from backend.batch import BatchState, run_batch
from backend.facilities import Hint, Ranked, build_batch, find, history, rank, stock_hints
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
    found: list[dict[str, Any]] = field(default_factory=list)
    hints: dict[str, Hint] = field(default_factory=dict)
    ranked: list[Ranked] = field(default_factory=list)
    batch: BatchState | None = None
    batch_task: asyncio.Task | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)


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
    Every call is checked by the dialling guard first. In test mode the first calls ring the
    builder's test phone and the rest are answered by simulated blood banks.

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
    run.batch = BatchState(request_id, run.need, run.language, settings, lk, run.on_event)

    async def go() -> list[dict[str, Any]]:
        try:
            return await run_batch(run.batch, entries, real=run.real, simulated=run.simulated, hints=run.hints)
        finally:
            await lk.aclose()

    run.batch_task = asyncio.create_task(go())
    await asyncio.to_thread(store.update_request, request_id, {"status": "calling"})
    planned = [{"facility_id": e["facility"]["id"], "name": e["facility"]["name"],
                "answered_by": "builder (test mode)" if i < run.real else "simulated blood bank"}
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
                         "answered_by": "builder (test mode)" if call["mode"] == "real" else "simulated blood bank",
                         "status": call["status"], "outcome": call.get("verified_outcome"),
                         "confirmed_facts": facts})
    confirmed = run.batch.confirmed if run.batch else 0
    status = "results_ready" if confirmed else ("no_result" if done else "calling")
    await asyncio.to_thread(store.update_request, request_id, {"status": status, "confirmed": confirmed})
    return {"done": done, "confirmed": confirmed, "outcomes": outcomes}


TOOLS = [find_facilities, fetch_stock_hints, rank_facilities, place_calls_batch, wait_for_results]
