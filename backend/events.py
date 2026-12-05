"""The event stream (build/HLD.md section 7): every step of a request, in order, for the console.

Ported from AgentHire's `backend/events.py`. `EventBus.publish` stores an event (Firestore
`events/{request_id}/items/{seq}`) and hands it to everyone watching that request;
`EventBus.stream` replays what is stored, then follows new events live, so a console that
reconnects with Last-Event-ID misses nothing.

Who publishes: inside the API process, the ADK agent (agent.step, agent.summary), the batch
(call.*, ranking.updated, map.pin) and the API itself (request.updated, mode.changed); the
caller worker posts call.line and call.fact to POST /internal/events with INTERNAL_API_TOKEN.

The API runs as one process on the VM, so sequence numbers come from an in-process counter
per request (seeded from the store when a request is first seen after a restart).
"""

from __future__ import annotations

import asyncio
import itertools
import threading
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any, Protocol

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend import store

HEARTBEAT_SECONDS = 15

EVENT_TYPES = frozenset({
    "request.updated", "agent.step", "agent.summary", "ranking.updated",
    "call.queued", "call.status", "call.refused", "call.retry_scheduled", "call.line", "call.fact",
    "call.outcome", "map.pin", "hold.status", "sms.sent", "mode.changed",
})


class Event(BaseModel):
    request_id: str
    seq: int
    type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    call_id: str | None = None
    at: str = ""  # when it was published (UTC, ISO 8601)


class EventStore(Protocol):
    def add(self, request_id: str, seq: int, data: dict[str, Any]) -> None: ...
    def after(self, request_id: str, after_seq: int) -> list[dict[str, Any]]: ...
    def last_seq(self, request_id: str) -> int: ...


class FirestoreEvents:
    def add(self, request_id: str, seq: int, data: dict[str, Any]) -> None:
        store.add_event(request_id, seq, data)

    def after(self, request_id: str, after_seq: int) -> list[dict[str, Any]]:
        return store.list_events(request_id, after_seq)

    def last_seq(self, request_id: str) -> int:
        return store.last_event_seq(request_id)


class MemoryEvents:
    """For tests and local runs without Firestore."""

    def __init__(self) -> None:
        self.items: dict[str, list[dict[str, Any]]] = {}

    def add(self, request_id: str, seq: int, data: dict[str, Any]) -> None:
        self.items.setdefault(request_id, []).append({**data, "seq": seq})

    def after(self, request_id: str, after_seq: int) -> list[dict[str, Any]]:
        return [e for e in self.items.get(request_id, []) if e["seq"] > after_seq]

    def last_seq(self, request_id: str) -> int:
        return max((e["seq"] for e in self.items.get(request_id, [])), default=0)


def _event(request_id: str, data: dict[str, Any]) -> Event:
    return Event(request_id=request_id, seq=data["seq"], type=data["type"], payload=data.get("payload") or {},
                 call_id=data.get("call_id"), at=data.get("at") or "")


class EventBus:
    """Stores events and fans them out to live subscribers. `publish` may be called from any
    thread; each subscriber is woken on its own event loop."""

    def __init__(self, events: EventStore):
        self._events = events
        self._lock = threading.Lock()
        self._ids = itertools.count()
        self._seq: dict[str, int] = {}
        self._subscribers: dict[int, tuple[str, asyncio.AbstractEventLoop, asyncio.Queue[Event]]] = {}

    def publish(self, request_id: str, type: str, payload: dict[str, Any] | None = None,
                call_id: str | None = None) -> Event:
        """Store an event, then notify that request's subscribers. Unknown types raise ValueError."""
        if type not in EVENT_TYPES:
            raise ValueError(f"unknown event type {type!r}")
        with self._lock:
            if request_id not in self._seq:
                self._seq[request_id] = self._events.last_seq(request_id)
            self._seq[request_id] += 1
            seq = self._seq[request_id]
            data = {"type": type, "payload": payload or {}, "call_id": call_id,
                    "at": datetime.now(timezone.utc).isoformat()}
            self._events.add(request_id, seq, data)
            event = _event(request_id, {**data, "seq": seq})
            targets = [(loop, queue) for rid, loop, queue in self._subscribers.values() if rid == request_id]
        for loop, queue in targets:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, event)
            except RuntimeError:  # that subscriber's loop has closed
                pass
        return event

    async def stream(self, request_id: str, after_seq: int = 0,
                     heartbeat_seconds: float = HEARTBEAT_SECONDS) -> AsyncIterator[Event | None]:
        """A request's events after `after_seq`, in order, forever; None as a heartbeat when
        nothing happens. Subscribes before replaying, and fills any gap from the store."""
        queue: asyncio.Queue[Event] = asyncio.Queue()
        key = next(self._ids)
        with self._lock:
            self._subscribers[key] = (request_id, asyncio.get_running_loop(), queue)
        last = after_seq
        try:
            for data in await asyncio.to_thread(self._events.after, request_id, last):
                event = _event(request_id, data)
                yield event
                last = event.seq
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=heartbeat_seconds)
                except TimeoutError:
                    yield None
                    continue
                if event.seq <= last:
                    continue
                if event.seq > last + 1:
                    for data in await asyncio.to_thread(self._events.after, request_id, last):
                        if data["seq"] >= event.seq:
                            break
                        yield _event(request_id, data)
                        last = data["seq"]
                yield event
                last = event.seq
        finally:
            with self._lock:
                self._subscribers.pop(key, None)


def format_sse(event: Event) -> str:
    """One server-sent event; its id is the request's sequence number (Last-Event-ID on reconnect)."""
    return f"id: {event.seq}\nevent: {event.type}\ndata: {event.model_dump_json()}\n\n"


# --- HTTP ------------------------------------------------------------------------

router = APIRouter()


class EventIn(BaseModel):
    """An event reported by a worker."""

    request_id: str
    type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    call_id: str | None = None


def check_token(request: Request, token: str | None) -> None:
    expected = request.app.state.settings.secrets.internal_api_token
    if expected and token != expected:
        raise HTTPException(status_code=401, detail="bad internal token")


@router.post("/internal/events", status_code=201)
def post_event(body: EventIn, request: Request, x_internal_token: str | None = Header(default=None)) -> Event:
    check_token(request, x_internal_token)
    if body.type not in {"call.line", "call.fact", "call.status"}:
        raise HTTPException(status_code=422, detail="workers may post call.line, call.fact and call.status only")
    return request.app.state.bus.publish(body.request_id, body.type, body.payload, body.call_id)


@router.get("/api/requests/{request_id}/events")
async def event_stream(request_id: str, request: Request, after: int | None = None,
                       last_event_id: str | None = Header(default=None)) -> StreamingResponse:
    """Server-sent events for one request; resumes after `after` or the Last-Event-ID header."""
    if after is None:
        after = int(last_event_id) if last_event_id and last_event_id.isdigit() else 0
    bus: EventBus = request.app.state.bus

    async def body() -> AsyncIterator[str]:
        yield "retry: 2000\n\n"
        async for event in bus.stream(request_id, after_seq=after):
            if await request.is_disconnected():
                break
            yield ": keep-alive\n\n" if event is None else format_sse(event)

    return StreamingResponse(body(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
