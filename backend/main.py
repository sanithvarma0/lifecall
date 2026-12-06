"""The LifeCall back end (FastAPI). Adapted from AgentHire's `backend/main.py`.

    uv run python -m uvicorn backend.main:create_app --factory --host 127.0.0.1 --port 8000

`create_app` is a factory, so importing this module opens no database; tests build their own
app with an in-memory event store and a fake run starter. One process: the ADK agent runs and
the batches of calls run inside it, as asyncio tasks.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from fastapi import FastAPI

from backend import api, events
from backend.events import EventBus, EventStore, FirestoreEvents
from backend.settings import Settings, get_settings

log = logging.getLogger("lifecall.main")


def start_agent_run(app: FastAPI, request_id: str, need: dict[str, Any], body: Any) -> None:
    """Hand a confirmed request to the ADK agent, in the background. Its steps and every call's
    progress go out on the event stream."""
    from agent.coordinator import run_request
    from agent.tools import Run

    settings: Settings = app.state.settings
    bus: EventBus = app.state.bus
    batch = settings.raw["batch"]

    def on_event(kind: str, payload: dict[str, Any]) -> None:
        try:
            bus.publish(request_id, kind, payload, call_id=payload.get("call_id"))
        except ValueError:
            log.warning("unpublished event %s", kind)

    real = batch["real_calls"] if body.real_calls is None else min(body.real_calls, batch["real_calls"])
    simulated = (batch["simulated_calls"] if body.simulated_calls is None
                 else min(body.simulated_calls, batch["size"] - real))
    # A judge's test mode (backend/judge.py), admitted by the API: their own phone rings for the
    # top centre with simulated ones alongside; or real blood banks only.
    mode = getattr(body, "call_mode", "demo")
    judge_rules = settings.raw.get("judge") or {}
    if mode == "my_phone":
        real, simulated = 1, int(judge_rules.get("phone_simulated", 2))
    elif mode == "real":
        real, simulated = int(judge_rules.get("real_per_request", 3)), 0
    run = Run(request_id, need, body.lat, body.lng, body.language, on_event, real=real, simulated=simulated,
              call_mode=mode, judge_phone=getattr(body, "judge_phone_e164", ""))
    text = (f"Request {request_id} is confirmed: {need['units']} units of {need['group']} {need['component']}, "
            f"urgency {body.urgency}, near {body.area_text}. Find it.")

    async def go() -> None:
        try:
            await run_request(run, text, settings)
        except Exception as exc:  # noqa: BLE001  (shown in the console, not swallowed)
            log.exception("agent run %s failed", request_id)
            on_event("request.updated", {"status": "failed", "error": f"{type(exc).__name__}: {exc}"[:300]})

    task = asyncio.get_running_loop().create_task(go())
    app.state.runs[request_id] = task
    task.add_done_callback(lambda _: app.state.runs.pop(request_id, None))


def resume_agent_run(app: FastAPI, request_id: str) -> None:
    """Resume the request's agent session after a hold approval, in the background."""
    from agent.coordinator import resume_for_hold
    from agent.tools import RUNS

    run = RUNS[request_id]

    async def go() -> None:
        try:
            await resume_for_hold(run)
        except Exception as exc:  # noqa: BLE001  (shown in the console, not swallowed)
            log.exception("hold run %s failed", request_id)
            run.on_event("hold.status", {"status": "failed", "error": f"{type(exc).__name__}: {exc}"[:300]})

    task = asyncio.get_running_loop().create_task(go())
    app.state.runs[request_id] = task
    task.add_done_callback(lambda _: app.state.runs.pop(request_id, None))


def create_app(settings: Settings | None = None, event_store: EventStore | None = None,
               start_run: Callable[..., None] | None = None,
               resume_run: Callable[..., None] | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="LifeCall")
    app.state.settings = settings
    app.state.bus = EventBus(event_store or FirestoreEvents())
    app.state.start_run = start_run or start_agent_run
    app.state.resume_run = resume_run or resume_agent_run
    app.state.runs = {}  # request_id -> running agent task (strong references)
    app.include_router(events.router)
    app.include_router(api.router)

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "test_mode": settings.test_mode, "runs": len(app.state.runs)}

    return app
