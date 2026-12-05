"""Call rooms and the agents in them (build/LLD.md, sections 5.1 and 5.2).

One room per call. The caller agent (`lifecall-caller`) is dispatched first and must have
joined before the other side arrives, or the other side would speak into silence. The other
side is either the builder's phone (test mode; scripts/call_me.py for now, `can_dial` with the
batch in S2) or a simulated blood bank (`dispatch_facility`). Grows into the batch's call
starter in S2.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from livekit import api

from backend.persona import Persona
from backend.settings import Settings


async def agent_joined(lk: api.LiveKitAPI, room: str, wait_s: float) -> bool:
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        found = await lk.room.list_participants(api.ListParticipantsRequest(room=room))
        if any(p.kind == api.ParticipantInfo.AGENT for p in found.participants):
            return True
        await asyncio.sleep(0.5)
    return False


async def open_call(lk: api.LiveKitAPI, settings: Settings, meta: dict[str, Any], join_wait_s: float = 20) -> str:
    """Open the call's room and dispatch the caller into it; return the room name once it has joined."""
    room = f"call-{meta['call_id']}"
    # LiveKit does not count agents as people in a room, so a simulated call (caller agent +
    # facility agent) looked empty and was closed at empty_timeout: with 60 s, every simulated
    # call still talking at 60 s was cut (concurrency test, 5 Dec). Keep the room for the whole
    # call; the caller deletes it when it hangs up.
    keep_s = settings.calls.time_cap_s + settings.calls.room_margin_s
    await lk.room.create_room(api.CreateRoomRequest(name=room, empty_timeout=keep_s, departure_timeout=keep_s))
    await lk.agent_dispatch.create_dispatch(api.CreateAgentDispatchRequest(
        agent_name=settings.agent_name, room=room, metadata=json.dumps(meta)))
    if not await agent_joined(lk, room, join_wait_s):
        await lk.room.delete_room(api.DeleteRoomRequest(room=room))
        raise RuntimeError(f"No agent named {settings.agent_name!r} joined within {join_wait_s} s")
    return room


async def dispatch_facility(lk: api.LiveKitAPI, settings: Settings, room: str, call_id: str,
                            persona: Persona) -> bool:
    """Send a simulated blood bank into the room. The `no_answer` behaviour sends nothing, so
    the caller's wait for the other side runs out and the call ends as no answer.
    Returns whether a facility was dispatched."""
    if persona.behaviour == "no_answer":
        return False
    await lk.agent_dispatch.create_dispatch(api.CreateAgentDispatchRequest(
        agent_name=settings.facility_agent_name, room=room,
        metadata=json.dumps({"call_id": call_id, "persona": persona.model_dump()})))
    return True
