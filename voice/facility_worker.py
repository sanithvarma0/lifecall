"""The facility worker: plays one simulated blood bank per job (build/LLD.md, section 5.3).

Dispatched into a call's room by backend/calls.py `dispatch_facility`, with its persona as the
job metadata. It sees nothing of LifeCall's data beyond that persona, has no tools, cannot dial,
and its own transcript is never saved: only the caller's transcript is evidence.

    uv run python -m voice.facility_worker dev      # laptop (AGENT_NAME for the caller differs)
    python -m voice.facility_worker start           # VM, lifecall-facility.service
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from typing import Any

from google.genai import types as gtypes
from livekit import rtc
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, JobProcess, cli, room_io
from livekit.plugins import google, silero

from backend.persona import Persona, persona_instructions
from backend.settings import get_settings
from voice.engine.prompt import CUES
from voice.worker import LIVE_LANGUAGES, log_disconnects

log = logging.getLogger("lifecall.facility")


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


# Its own health-check port: the caller worker holds LiveKit's default (8081) on the same VM,
# and the second worker to start crashed in a restart loop (4 Dec).
server = AgentServer(setup_fnc=prewarm, port=int(get_settings().raw["workers"]["facility_health_port"]))


@server.rtc_session(agent_name=get_settings().facility_agent_name)
async def entrypoint(ctx: JobContext) -> None:
    settings = get_settings()
    meta = json.loads(ctx.job.metadata or "{}")
    persona = Persona.model_validate(meta["persona"])
    log.info("Simulated %s (%s) for call %s", persona.facility_name, persona.behaviour, meta.get("call_id"))
    await ctx.connect()
    log_disconnects(ctx, lambda name, **details: log.info("call %s: %s %s", meta.get("call_id"), name, details))
    try:
        caller = await asyncio.wait_for(
            ctx.wait_for_participant(kind=[rtc.ParticipantKind.PARTICIPANT_KIND_AGENT]),
            timeout=settings.turn_taking.live.join_wait_s)
    except (asyncio.TimeoutError, RuntimeError):
        log.warning("No caller joined; leaving")
        return

    model = google.realtime.RealtimeModel(
        model=settings.models.live, vertexai=True, project=settings.models.project,
        location=settings.models.live_location, voice=settings.voice.simulated_voices[persona.gender],
        language=LIVE_LANGUAGES[persona.language],
        input_audio_transcription=gtypes.AudioTranscriptionConfig())
    session = AgentSession(llm=model, vad=ctx.proc.userdata["vad"])
    await session.start(
        agent=Agent(instructions=persona_instructions(persona)), room=ctx.room,
        room_options=room_io.RoomOptions(
            participant_kinds=[rtc.ParticipantKind.PARTICIPANT_KIND_AGENT],
            participant_identity=caller.identity))
    # Pick up like staff do: the caller waits for this hello before it speaks.
    session.generate_reply(instructions=CUES["picked_up"])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if len(sys.argv) == 1:
        sys.argv.append("dev")
    cli.run_app(server)
