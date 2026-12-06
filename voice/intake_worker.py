"""The intake worker: LifeCall's voice in the console (Gemini Live, native audio).

Dispatched into a browser room by POST /api/intake (backend/api.py). It talks with the person who
needs blood, fills the request through `update_request` (voice/intake.py checks every value), and
sends each change to the console on the `lifecall.intake` data topic. It cannot dial or send
anything: the person taps Confirm in the console. Live transcripts reach the console through
LiveKit's own transcription stream.

    uv run python -m voice.intake_worker dev      # laptop (INTAKE_AGENT_NAME differs from the VM's)
    python -m voice.intake_worker start           # VM, lifecall-intake.service
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from typing import Any, Literal

from google.genai import types as gtypes
from livekit import api, rtc
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, JobProcess, cli, function_tool, room_io
from livekit.plugins import google, silero

from backend.models import Language
from backend.settings import get_settings
from voice.intake import OPENING_CUE, TOPIC, IntakeState, instructions
from voice.engine.speech_text import normalise_transcript, strip_transcript_markers
from voice.worker import TOOL_BEHAVIOURS, live_voice, log_disconnects

log = logging.getLogger("lifecall.intake")

Group = Literal["A+", "A-", "B+", "B-", "O+", "O-", "AB+", "AB-", "Oh+", "Oh-"]
Component = Literal["PRBC", "whole_blood", "platelets_sdp", "platelets_rdp", "ffp", "cryo"]


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


# Its own health-check port: the caller (8081) and facility (8082) workers share the VM.
server = AgentServer(setup_fnc=prewarm, port=int(get_settings().raw["workers"]["intake_health_port"]))


@server.rtc_session(agent_name=get_settings().intake_agent_name)
async def entrypoint(ctx: JobContext) -> None:
    settings = get_settings()
    limits = settings.raw["intake"]
    meta = json.loads(ctx.job.metadata or "{}")
    area = meta.get("area") or None
    state = IntakeState(area_known=bool(area))
    log.info("Intake %s (area known: %s)", ctx.room.name, bool(area))
    await ctx.connect()
    log_disconnects(ctx, lambda name, **details: log.info("intake %s: %s %s", ctx.room.name, name, details))
    try:
        person = await asyncio.wait_for(
            ctx.wait_for_participant(kind=[rtc.ParticipantKind.PARTICIPANT_KIND_STANDARD]),
            timeout=float(limits["join_wait_s"]))
    except (asyncio.TimeoutError, RuntimeError):
        log.warning("Nobody joined %s; leaving", ctx.room.name)
        return

    async def send(message: dict) -> None:
        try:
            await ctx.room.local_participant.publish_data(json.dumps(message).encode(), reliable=True, topic=TOPIC)
        except Exception as exc:  # noqa: BLE001  (the conversation goes on; the console misses one update)
            log.warning("publish failed: %s", exc)

    ending = asyncio.Event()

    async def finish(reason: str) -> None:
        if ending.is_set():
            return
        ending.set()
        # Let the goodbye play, then close the room (the console sees the agent leave).
        deadline = time.monotonic() + float(limits["goodbye_wait_s"])
        quiet_since: float | None = None
        while time.monotonic() < deadline:
            if session.agent_state == "speaking":
                quiet_since = None
            elif quiet_since is None:
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= 1.0:
                break
            await asyncio.sleep(0.2)
        log.info("Intake %s ended: %s; %s", ctx.room.name, reason, state.fields())
        await send({"type": "ended", "reason": reason})
        try:
            await ctx.api.room.delete_room(api.DeleteRoomRequest(room=ctx.room.name))
        except Exception:  # noqa: BLE001
            pass

    class IntakeAgent(Agent):
        @function_tool
        async def update_request(self, group: Group | None = None, component: Component | None = None,
                                 units: int | None = None, urgency: Literal["now", "today"] | None = None,
                                 area: str | None = None) -> str:
            """Save what the person said about their request. Call it every time they state or correct
            any detail, with only the details they just gave.

            Args:
                group: The blood group with positive or negative, as a code (for example O- for O negative).
                component: The component the doctor asked for, as a code.
                units: How many units they need.
                urgency: now, or today if they said later today.
                area: A place they named where the blood is needed (a hospital or locality), in English letters.
            """
            result = state.update(group=group, component=component, units=units, urgency=urgency, area=area)
            log.info("update_request -> %s", result)
            await send(state.message())
            return json.dumps(result)

        @function_tool
        async def end_conversation(self) -> str:
            """End the conversation, after your short goodbye."""
            asyncio.create_task(finish("goodbye"))
            return "Ending after your goodbye."

    model = google.realtime.RealtimeModel(
        model=settings.models.live, vertexai=True, project=settings.models.project,
        location=settings.models.live_location, voice=live_voice(settings, Language.ENGLISH),
        input_audio_transcription=gtypes.AudioTranscriptionConfig(),
        output_audio_transcription=gtypes.AudioTranscriptionConfig(),
        tool_behavior=TOOL_BEHAVIOURS["blocking"])
    session = AgentSession(llm=model, vad=ctx.proc.userdata["vad"])

    # Both sides' words go to the log (the same words a confirmed request keeps), so a drift in
    # language or a wrong claim can be read afterwards; the person's words also set the reply
    # language that every update_request answer repeats.
    @session.on("user_input_transcribed")
    def _heard(ev: Any) -> None:
        if getattr(ev, "is_final", False) and (text := normalise_transcript((ev.transcript or "").strip())):
            before = state.language
            now = state.person_said(text)
            log.info("PERSON (%s): %s", now, text)
            if now != before:
                log.info("Reply language: %s -> %s", before, now)

    @session.on("conversation_item_added")
    def _said(ev: Any) -> None:
        item = getattr(ev, "item", None)
        if getattr(item, "role", None) == "assistant" and (
                text := strip_transcript_markers((item.text_content or "").strip())):
            log.info("LIFECALL: %s", text)
    await session.start(agent=IntakeAgent(instructions=instructions(area)), room=ctx.room,
                        room_options=room_io.RoomOptions(participant_identity=person.identity))
    await send(state.message())
    # The person closed the page or lost the connection: stop, rather than talk to an empty room.
    ctx.room.on("participant_disconnected",
                lambda p: p.identity == person.identity and asyncio.create_task(finish("left")))
    session.generate_reply(instructions=OPENING_CUE)

    # A cap on the conversation's length: it is a short intake, and a forgotten tab costs model time.
    try:
        await asyncio.wait_for(ending.wait(), timeout=float(limits["max_minutes"]) * 60)
    except asyncio.TimeoutError:
        await finish("time limit")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if len(sys.argv) == 1:
        sys.argv.append("dev")
    cli.run_app(server)
