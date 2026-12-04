"""The LiveKit caller worker: one job per call (build/LLD.md, section 5).

Adapted from AgentHire's `voice/worker.py` (room joining, waiting for the phone to be
answered, the greeting pause, hanging up by closing the room).

VOICE_MODE=live (option B in TECH_STACK.md, section 3): Gemini 3.8 Live, speech to
speech, in asia-south1. The call is still driven by the conversation engine: the same
instructions from the call type, and the same four tools with the same guards
(`record_fact` refuses a quote the other side did not say; `end_conversation` refuses
without an outcome). The other side's words come from Gemini's input transcription.

VOICE_MODE=cascade (option A) runs every turn through TextConversation; it is added
after the Live test.

Until the back end exists, each call writes its log to data/calls/<call_id>.json
(git-ignored), which scripts/call_me.py prints.

    uv run python -m voice.worker dev
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any

from google.genai import types as gtypes
from livekit import api, rtc
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, JobProcess, RunContext, cli, function_tool
# Plugins must be imported at module load (LiveKit registers them on the main thread).
from livekit.plugins import google, silero

from backend.models import ConversationRecord, Language
from backend.settings import ROOT, LiveCallTimings, Settings, get_settings
from voice.engine.kinds import build_record
from voice.engine.prompt import CUES, build_instructions
from voice.engine.state import ConversationState
from voice.engine.tools import call_tool

log = logging.getLogger("lifecall.worker")

CALL_LOG_DIR = ROOT / "data" / "calls"
# Timings come from config.yaml (turn_taking.live) and every note to the model from
# voice/engine/prompt.py (CUES), so this file holds no tunable value and no model-facing wording.


class CallLog:
    """What happened on one call, written to a file when the call ends."""

    def __init__(self, call_id: str, meta: dict[str, Any]):
        self.path = CALL_LOG_DIR / f"{call_id}.json"
        self.started = time.time()
        self.data: dict[str, Any] = {"call_id": call_id, "meta": meta, "lines": [], "tools": [], "turns": [],
                                     "events": []}

    def t(self) -> float:
        return round(time.time() - self.started, 2)

    def line(self, speaker: str, text: str) -> None:
        self.data["lines"].append({"seq": len(self.data["lines"]) + 1, "t": self.t(), "speaker": speaker,
                                   "text": text})

    def event(self, name: str, **details: Any) -> None:
        self.data["events"].append({"t": self.t(), "event": name, **details})

    def write(self, state: ConversationState | None) -> None:
        if state is not None:
            self.data["result"] = {
                "outcome": state.outcome.value if state.outcome else None,
                "facts": [f.model_dump(include={"name", "value", "said_as"}) for f in state.facts.values()],
                "missing_required": state.missing_required, "do_not_call": state.do_not_call,
                "end_reason": state.end_reason, "reply_language": state.reply_language.value,
            }
        CALL_LOG_DIR.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")


def call_record(settings: Settings, meta: dict[str, Any]) -> ConversationRecord:
    need = meta["need"]
    shareable = {"blood group": need["group"], "component": need["component"], "units needed": str(need["units"])}
    facility = meta.get("facility") or {}
    if facility.get("name"):
        shareable["blood bank being called"] = facility["name"]
    return build_record(meta.get("kind", "blood_bank_availability"), Language(meta.get("language", "te")),
                        time_cap_seconds=int(meta.get("time_cap_s", settings.calls.time_cap_s)),
                        wrap_up_at_seconds=settings.calls.wrap_up_s, shareable=shareable)


class LiveCallAgent(Agent):
    """Gemini Live speaks and listens; the engine's tools record what is found out."""

    def __init__(self, state: ConversationState, instructions: str, call_log: CallLog, on_end: Any,
                 timings: LiveCallTimings):
        super().__init__(instructions=instructions)
        self.state = state
        self.call_log = call_log
        self.on_end = on_end
        self.timings = timings
        self.end_reason: str | None = None  # set once end_conversation is accepted

    async def _tool(self, name: str, arguments: dict[str, Any]) -> str:
        result = call_tool(self.state, name, arguments)
        # A fact may be recorded a moment before their words are transcribed: keep checking.
        waited = 0.0
        while (name == "record_fact" and result.startswith("Refused: the other person has not said that")
               and waited < self.timings.quote_wait_s):
            await asyncio.sleep(self.timings.quote_poll_s)
            waited += self.timings.quote_poll_s
            result = call_tool(self.state, name, arguments)
        if name == "end_conversation" and self.state.ended:
            # Gemini Live may send end_conversation before the record_fact of the same turn
            # (audition call 1, 4 Dec: "not available" was lost). Keep the call open for facts
            # until the goodbye has been spoken; the hang-up ends it for good.
            self.end_reason = self.state.end_reason
            self.state.ended, self.state.end_reason = False, None
            self.on_end()
        self.call_log.data["tools"].append({"t": self.call_log.t(), "name": name, "arguments": arguments,
                                            "result": result})
        log.info("tool %s %s -> %s", name, arguments, result)
        # Gemini Live answers every tool result (Vertex AI cannot mark one silent); these notes
        # keep that answer from being a second goodbye or a repeated question.
        if name == "end_conversation" and result == "Ending the conversation.":
            return f"{result} {CUES['after_goodbye']}"
        return f"{result} {CUES['after_tool']}"

    @function_tool()
    async def record_fact(self, context: RunContext, name: str, value: str, said_as: str) -> str:
        """Record something the other person told you that you were asked to find out.

        Args:
            name: Which fact this is, one of the facts to find out (for example available, units, hold_possible).
            value: The value in a plain normalised form, for example 3 for three units, yes or no, or a time.
            said_as: The other person's own words, exactly as they said them.
        """
        return await self._tool("record_fact", {"name": name, "value": value, "said_as": said_as})

    @function_tool()
    async def set_outcome(self, context: RunContext, outcome: str) -> str:
        """Record how this call has turned out, as soon as you know.

        Args:
            outcome: One of available, not_available, call_back_later, wrong_number, declined, no_answer.
        """
        return await self._tool("set_outcome", {"outcome": outcome})

    @function_tool()
    async def mark_do_not_call(self, context: RunContext) -> str:
        """Use only when they ask not to be called again."""
        return await self._tool("mark_do_not_call", {})

    @function_tool()
    async def end_conversation(self, context: RunContext, reason: str) -> str:
        """End the call, after you have said a short goodbye.

        Args:
            reason: Why the call is ending.
        """
        return await self._tool("end_conversation", {"reason": reason})


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()
    import httpcore._async.http11  # noqa: F401  (heavy imports stalled audio on a first call)


server = AgentServer(setup_fnc=prewarm)


async def wait_until_answered(ctx: JobContext, participant: rtc.RemoteParticipant, timeout_s: float) -> bool:
    """A dialled phone joins the room while ringing; wait until it is picked up."""
    answered = asyncio.Event()

    def check(*_: Any) -> None:
        if participant.attributes.get("sip.callStatus") == "active":
            answered.set()

    ctx.room.on("participant_attributes_changed", check)
    check()
    try:
        await asyncio.wait_for(answered.wait(), timeout=timeout_s)
        return True
    except TimeoutError:
        return False
    finally:
        ctx.room.off("participant_attributes_changed", check)


def live_voice(settings: Settings, language: Language) -> str:
    """The Gemini Live voice for a language (config.yaml voice.voices), or a default for its gender."""
    _, option = settings.voice.voice_for(language.value)
    return option.name if option.provider == "google" and option.name else settings.voice.live_fallback[option.gender]


LIVE_LANGUAGES = {Language.TELUGU: "te-IN", Language.HINDI: "hi-IN", Language.ENGLISH: "en-IN"}


def live_model(settings: Settings, record: ConversationRecord, voice: str, set_language: bool = True) -> Any:
    # The call's language is given to Gemini Live (builder's decision, 4 Dec), to test whether
    # it sharpens Telugu pronunciation and recognition; a call may still switch language.
    language = {"language": LIVE_LANGUAGES[record.language]} if set_language else {}
    return google.realtime.RealtimeModel(
        model=settings.models.live, vertexai=True, project=settings.models.project,
        location=settings.models.live_location, voice=voice, **language,
        input_audio_transcription=gtypes.AudioTranscriptionConfig(),
        output_audio_transcription=gtypes.AudioTranscriptionConfig(),
    )


@server.rtc_session(agent_name=get_settings().agent_name)
async def entrypoint(ctx: JobContext) -> None:
    settings = get_settings()
    timings = settings.turn_taking.live
    meta = json.loads(ctx.job.metadata or "{}")
    call_id = meta.get("call_id", ctx.room.name)
    call_log = CallLog(call_id, meta)
    record = call_record(settings, meta)
    # A test call that picks another voice also says its gender (scripts/call_me.py --gender),
    # because the agent uses it for gendered word forms.
    def gender_for(lang: Language) -> str:
        return meta.get("gender") or settings.voice.gender_for(lang.value)

    state = ConversationState(record, gender_for=gender_for)
    instructions = build_instructions(record, gender_for(record.language))
    log.info("Call %s: %s in %s, mode %s", call_id, record.kind, record.language.value, settings.voice_mode)
    ctx.add_shutdown_callback(lambda: asyncio.to_thread(call_log.write, state))

    await ctx.connect()
    try:
        participant = await asyncio.wait_for(ctx.wait_for_participant(), timeout=timings.join_wait_s)
    except (asyncio.TimeoutError, RuntimeError):
        call_log.event("nobody_joined")
        state.end("no answer")
        ctx.shutdown(reason="nobody joined")
        return
    on_phone = participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP
    call_log.event("joined", kind="phone" if on_phone else "agent")
    if on_phone and not await wait_until_answered(ctx, participant, timings.answer_wait_s):
        call_log.event("not_answered")
        state.end("no answer")
        ctx.shutdown(reason="no answer")
        return
    call_log.event("answered")
    state.restart_clock()  # the time cap counts from the answer

    if settings.voice_mode != "live":
        raise NotImplementedError("VOICE_MODE=cascade is added after the Live test")

    hanging_up = asyncio.Event()

    async def hang_up(reason: str) -> None:
        if hanging_up.is_set():
            return
        hanging_up.set()
        if not state.ended:
            state.end(reason)
        call_log.event("hang_up", reason=reason)
        await asyncio.sleep(1.0)  # let the last words leave the line
        try:
            await session.aclose()
        except Exception as exc:  # noqa: BLE001
            log.warning("Session close: %s", exc)
        try:
            await ctx.api.room.delete_room(api.DeleteRoomRequest(room=ctx.room.name))
        except Exception as exc:  # noqa: BLE001
            log.warning("Could not close room: %s", exc)

    async def hang_up_after_goodbye() -> None:
        # Gemini Live can send end_conversation after the goodbye has finished playing
        # (audition call 2, 4 Dec: the line stayed open), so waiting for "speaking ended"
        # is not enough. Wait until the agent has been quiet for a moment, which also gives
        # a late record_fact time to land, then hang up.
        deadline = time.monotonic() + timings.end_max_wait_s
        quiet_since: float | None = None
        while time.monotonic() < deadline and not hanging_up.is_set():
            if session.agent_state == "speaking":
                quiet_since = None
            elif quiet_since is None:
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= timings.end_quiet_s:
                break
            await asyncio.sleep(0.2)
        await hang_up(agent.end_reason or state.end_reason or "ended")

    end_accepted = asyncio.Event()

    def on_end() -> None:
        end_accepted.set()
        asyncio.create_task(hang_up_after_goodbye())

    # A test call may ask for another voice (scripts/call_me.py --voice); otherwise config.yaml decides.
    voice = meta.get("voice") or live_voice(settings, record.language)
    set_language = meta.get("set_language", True)
    call_log.data["voice"] = voice
    call_log.data["language_set"] = LIVE_LANGUAGES[record.language] if set_language else None
    session = AgentSession(llm=live_model(settings, record, voice, set_language), vad=ctx.proc.userdata["vad"])
    agent = LiveCallAgent(state, instructions, call_log, on_end, timings)
    timing = {"stopped": None}
    heard_hello = asyncio.Event()
    agent_started = asyncio.Event()  # the agent has begun speaking at least once

    @session.on("user_input_transcribed")
    def _heard(ev: Any) -> None:
        if getattr(ev, "is_final", False) and (text := (ev.transcript or "").strip()):
            heard_hello.set()
            state.person_said(text)
            call_log.line("other", text)
            log.info("OTHER: %s", text)

    @session.on("speech_created")
    def _speech(ev: Any) -> None:
        # Gemini Live answers the end_conversation result as well, and that answer is never
        # wanted: on the Hindi re-test (4 Dec) it read the note aloud in English ("The
        # conversation has already ended."). The goodbye was created before the end was
        # accepted, so any speech created after it is cut before it plays.
        if end_accepted.is_set():
            ev.speech_handle.interrupt(force=True)
            call_log.event("speech_after_goodbye_cut")
            log.info("Cut a speech created after the goodbye")

    @session.on("conversation_item_added")
    def _item(ev: Any) -> None:
        item = getattr(ev, "item", None)
        if getattr(item, "role", None) == "assistant" and (text := (item.text_content or "").strip()):
            call_log.line("agent", text)
            log.info("AGENT: %s", text)

    @session.on("user_state_changed")
    def _user_state(ev: Any) -> None:
        if getattr(ev, "old_state", None) == "speaking":
            timing["stopped"] = time.perf_counter()

    @session.on("agent_state_changed")
    def _agent_state(ev: Any) -> None:
        new, old = getattr(ev, "new_state", None), getattr(ev, "old_state", None)
        if new == "speaking":
            agent_started.set()
        if new == "speaking" and timing["stopped"] is not None:
            gap = round(time.perf_counter() - timing["stopped"], 2)
            call_log.data["turns"].append({"t": call_log.t(), "stopped_to_voice_s": gap})
            log.info("Turn: other side stopped -> agent voice %.2f s", gap)
            timing["stopped"] = None
        if old == "speaking" and new != "speaking":
            state.after_agent_reply()
            if state.ended:
                asyncio.create_task(hang_up(agent.end_reason or state.end_reason or "ended"))

    @session.on("close")
    def _closed(ev: Any) -> None:
        if not state.ended:
            state.end("the other side hung up")

    async def enforce_time_cap() -> None:
        await asyncio.sleep(max(0.0, record.time_cap_seconds - state.seconds_elapsed))
        if not hanging_up.is_set():
            await hang_up("time cap reached")

    log.info("Voice: %s", voice)
    await session.start(agent=agent, room=ctx.room)
    heard = False
    if on_phone:
        try:
            await asyncio.wait_for(heard_hello.wait(), timeout=timings.hello_wait_s)
            call_log.event("heard_hello")
            heard = True
        except TimeoutError:
            call_log.event("no_hello")
    asyncio.create_task(enforce_time_cap())
    # Gemini Live answers a "hello" by itself, and the hello's transcript can arrive after that
    # answer has started. Asking for the opening as well made it start twice (second Hindi test
    # call, 4 Dec). After a hello, give the model a moment to begin on its own.
    if heard and not agent_started.is_set():
        try:
            await asyncio.wait_for(agent_started.wait(), timeout=timings.opening_self_start_s)
        except TimeoutError:
            pass
    if agent_started.is_set():
        call_log.event("opening_by_model")
    else:
        call_log.event("opening_requested")
        session.generate_reply(instructions=CUES["connected"])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if len(sys.argv) == 1:
        sys.argv.append("dev")
    cli.run_app(server)
