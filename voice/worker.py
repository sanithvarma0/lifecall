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
from livekit.agents import (Agent, AgentServer, AgentSession, JobContext, JobProcess, RunContext, cli,
                            function_tool, room_io)
# Plugins must be imported at module load (LiveKit registers them on the main thread).
from livekit.plugins import google, silero

try:
    from livekit.plugins import noise_cancellation
except Exception as exc:  # noqa: BLE001  (calls still work unfiltered, as in SevaMitra)
    noise_cancellation = None
    logging.getLogger("lifecall.worker").warning("Noise cancellation plugin unavailable: %s", exc)

from backend.models import SETTLED, ConversationRecord, Language
from backend.settings import ROOT, LiveCallTimings, Settings, get_settings
from backend.text_match import says_goodbye
from voice.engine.kinds import build_record
from voice.engine.prompt import CUES, build_instructions
from voice.engine.speech_text import last_question, normalise_transcript, strip_transcript_markers
from voice.engine.state import ConversationState
from voice.engine.tools import call_tool, tool_specs

log = logging.getLogger("lifecall.worker")

CALL_LOG_DIR = ROOT / "data" / "calls"
# Timings come from config.yaml (turn_taking.live) and every note to the model from
# voice/engine/prompt.py (CUES), so this file holds no tunable value and no model-facing wording.


class EventPoster:
    """Posts a call's live events (call.line, call.fact) to the API's /internal/events, so the
    console shows the transcript as it happens. Fire-and-forget: a slow or absent API never
    holds up the call. Only calls that belong to a request (meta["request_id"]) post."""

    def __init__(self, settings: Settings, request_id: str, call_id: str):
        import httpx

        self._client = httpx.AsyncClient(timeout=5.0)
        self._url = settings.internal_api_url.rstrip("/") + "/internal/events"
        self._headers = {"x-internal-token": settings.secrets.internal_api_token}
        self._request_id, self._call_id = request_id, call_id
        self._tasks: set[asyncio.Task] = set()

    def __call__(self, type_: str, payload: dict[str, Any]) -> None:
        task = asyncio.get_running_loop().create_task(self._post(type_, payload))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _post(self, type_: str, payload: dict[str, Any]) -> None:
        try:
            await self._client.post(self._url, headers=self._headers, json={
                "request_id": self._request_id, "call_id": self._call_id, "type": type_,
                "payload": {"call_id": self._call_id, **payload}})
        except Exception as exc:  # noqa: BLE001
            log.warning("event %s not posted: %s", type_, exc)

    async def aclose(self) -> None:
        if self._tasks:
            await asyncio.wait(self._tasks, timeout=3.0)
        await self._client.aclose()


class CallLog:
    """What happened on one call, written to a file when the call ends."""

    def __init__(self, call_id: str, meta: dict[str, Any]):
        self.path = CALL_LOG_DIR / f"{call_id}.json"
        self.started = time.time()
        self.data: dict[str, Any] = {"call_id": call_id, "meta": meta, "lines": [], "tools": [], "turns": [],
                                     "events": []}
        self.notify: Any = None  # EventPoster, when the call belongs to a request

    def t(self) -> float:
        return round(time.time() - self.started, 2)

    def line(self, speaker: str, text: str) -> None:
        entry = {"seq": len(self.data["lines"]) + 1, "t": self.t(), "speaker": speaker, "text": text}
        self.data["lines"].append(entry)
        if self.notify:
            self.notify("call.line", entry)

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
    # A real blood bank in a judged test is told no patient is waiting, so nothing is "needed".
    units_label = "units to ask about" if meta.get("kind") == "blood_bank_test_check" else "units needed"
    shareable = {"blood group": need["group"], "component": need["component"], units_label: str(need["units"])}
    facility = meta.get("facility") or {}
    if facility.get("name"):
        shareable["blood bank being called"] = facility["name"]
    hold = meta.get("hold")
    if hold:
        # A hold call (LLD 5.1): the patient's name only with the family's consent, the family's
        # number only if the coordinator ticked "share number"; never otherwise.
        shareable["units to keep aside"] = str(hold["units"])
        earlier = hold.get("earlier") or {}
        if earlier.get("time"):
            shareable["when you called earlier today"] = earlier["time"]
        if earlier.get("person"):
            shareable["person spoken to on the earlier call"] = earlier["person"]
        if hold.get("requester_name"):
            shareable["patient's name"] = hold["requester_name"]
        if hold.get("requester_phone"):
            shareable["family's phone number"] = hold["requester_phone"]
    return build_record(meta.get("kind", "blood_bank_availability"), Language(meta.get("language", "te")),
                        time_cap_seconds=int(meta.get("time_cap_s", settings.calls.time_cap_s)),
                        wrap_up_at_seconds=settings.calls.wrap_up_s, shareable=shareable)


class CallEnding:
    """How a call ends: the goodbye, then the hang-up, with nothing said after it.

    The other side stopping (voice activity) and the agent starting to speak are timed,
    because the other side's transcript arrives up to 2 s late (noisy-line call B, 4 Dec)."""

    def __init__(self) -> None:
        self.accepted = asyncio.Event()       # end_conversation was accepted
        self.allow_goodbye = asyncio.Event()  # let one new speech through: the goodbye asked for
        self.hung_up = asyncio.Event()
        self.person_stopped_at: float | None = None
        self.agent_started_at: float | None = None
        self.last_agent_line = ""
        self.last_agent_line_at: float | None = None
        self.question_since: float | None = None  # when an unanswered question of the agent's began
        self.settled = False
        self.on_accepted: Any = None
        self.on_settled_hook: Any = None
        self.goodbye_word_asked = False

    def needs_goodbye_word(self) -> bool:
        """Whether the agent's last line, about to be its last on the call, has no phone goodbye
        in it (backend/lang/goodbye.yaml), and one has not been asked for yet. The Omega call
        (5 Dec) ended on "మీ దగ్గర లేనందుకు థాంక్స్ అండి" and the line went quiet."""
        return bool(self.last_agent_line) and not self.goodbye_word_asked and not says_goodbye(self.last_agent_line)

    def on_end(self) -> None:
        self.accepted.set()
        if self.on_accepted:
            self.on_accepted()

    def on_settled(self) -> None:
        """A settled outcome (not available, wrong number, call back later, ...) was set."""
        first = not self.settled
        self.settled = True
        if first and self.on_settled_hook:
            self.on_settled_hook()

    def agent_said(self, text: str) -> None:
        self.last_agent_line, self.last_agent_line_at = text, time.monotonic()
        if last_question(text) and self.question_since is None:
            self.question_since = self.last_agent_line_at

    def person_answered(self) -> None:
        """Their words have been transcribed: whatever they said, the agent's question had its
        answer. Their voice starting is not enough (call f26a, 6 Dec: the bank began answering
        "what must the family bring?", that cleared the question, and the agent said goodbye
        over the answer and hung up)."""
        self.question_since = None

    def question_unanswered(self, wait_s: float) -> bool:
        """Whether the agent asked something they have not answered yet (call f76b, 5 Dec: it
        asked "how many units?" and hung up 2.6 s later). The question stops holding the call
        open after wait_s of quiet, counted from the question or from the moment they last
        stopped speaking, whichever is later, so a long answer still being transcribed holds it."""
        if self.question_since is None:
            return False
        since = max(self.question_since, self.person_stopped_at or 0.0)
        return time.monotonic() - since < wait_s

    def closing_line_given(self) -> bool:
        """Whether the agent's reply to their latest words is in, and is not a question: the
        closing line. Judged by the turn's shape, not by goodbye words in any language (Vapi's
        endCallPhrases match words; that would not hold across Telugu, Hindi and English)."""
        if self.last_agent_line_at is None:
            return False
        answered_latest = self.person_stopped_at is None or self.last_agent_line_at > self.person_stopped_at
        return answered_latest and not last_question(self.last_agent_line)

    def said_goodbye(self) -> bool:
        """Whether the agent's last line was a closing with a phone goodbye in it (not a question)."""
        return bool(self.last_agent_line) and says_goodbye(self.last_agent_line) and not last_question(
            self.last_agent_line)

    def reply_overdue(self, wait_s: float) -> bool:
        """Whether they stopped speaking wait_s ago or more and no reply of the agent's has begun
        since (hold call 1623, 6 Dec: 40 s of silence from the agent while the tester talked)."""
        return (self.person_stopped_at is not None and not self.replied()
                and time.monotonic() - self.person_stopped_at >= wait_s)

    def replied(self) -> bool:
        """Whether the agent has begun speaking since the other side last stopped."""
        return self.agent_started_at is not None and (
            self.person_stopped_at is None or self.agent_started_at > self.person_stopped_at)

    def goodbye_given(self) -> bool:
        """Whether a goodbye has begun: the agent is replying to their latest words, or its last
        line was a closing (not a question). The second holds even if they spoke after it
        ("ok, bye"): on call e987 (4 Dec) their voice after the goodbye made the worker ask
        for one more."""
        return self.replied() or (bool(self.last_agent_line) and not last_question(self.last_agent_line))

    async def goodbye_started(self, wait_s: float) -> bool:
        deadline = time.monotonic() + wait_s
        while not self.goodbye_given() and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
        return self.goodbye_given()


async def close_call(delete_room: Any, close_session: Any, ending: CallEnding, *, last_words_s: float,
                     session_close_s: float) -> None:
    """Hang up: let the last words reach the phone, close the line, then close the model session.

    The line goes first. Closing the Gemini session first kept the phone connected in silence for
    about 13 s on every call (5 Dec, 4 real and ~20 simulated calls: the close waited 5 s on a cut
    reply, then more), and a tester said "ఇంకా…" into the dead air. Once the room is gone nothing
    the model says can reach the phone, so the held end_conversation result is released after."""
    await asyncio.sleep(last_words_s)
    try:
        await delete_room()
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not close room: %s", exc)
    try:
        await asyncio.wait_for(close_session(), timeout=session_close_s)
    except Exception as exc:  # noqa: BLE001  (TimeoutError included: the line is already closed)
        log.warning("Session close: %s", type(exc).__name__)
    ending.hung_up.set()


class OpeningGuard:
    """Keeps the call to one opening. The opening phase lasts until the other side speaks
    after the agent's first speech; any second speech created in it is a second opening."""

    def __init__(self) -> None:
        self.speeches = 0
        self.still_opening = True

    def person_spoke(self) -> None:
        if self.speeches >= 1:  # they answered the opening: normal conversation from here
            self.still_opening = False


class RepeatGuard:
    """One question per turn of theirs. Judge test call (r_1206-095422-d7d1, 6 Dec): LifeCall asked
    how many units, saved the fact it had just heard, and Gemini spoke again straight after the tool
    answer, asking the same thing a second time (twice in one call, 0.4 s after the question).

    A speech that begins within `window_s` of the agent finishing a line that asked a question,
    before the other side has made any sound since, is a repeat and is cut. A re-prompt after a
    real silence is longer than the window, and a line that did not ask anything (an
    acknowledgement before a tool call) lets the next speech through."""

    def __init__(self, window_s: float = 3.0) -> None:
        self.window_s = window_s
        self.asked_at: float | None = None  # when the agent's last line, a question, was added

    def agent_line(self, text: str, now: float) -> None:
        self.asked_at = now if text.rstrip().rstrip("\"'”’ ").endswith(("?", "？")) else None

    def person_spoke(self) -> None:
        self.asked_at = None

    def is_repeat(self, now: float) -> bool:
        return self.asked_at is not None and now - self.asked_at <= self.window_s


def kind_tools(agent: "LiveCallAgent", state: ConversationState) -> list[Any]:
    """The call type's tools, with the same schemas the text conversation uses (voice/engine/tools.py):
    each call type's own facts and outcomes. Typed-in tool descriptions offered a hold call the
    availability outcomes (call d179, 5 Dec: it set "available", was refused, and never hung up)."""
    tools = []
    for spec in tool_specs(state):
        fn = spec["function"]
        tools.append(_live_tool(agent, fn["name"], fn["description"], _plain_schema(fn["parameters"])))
    return tools


def _plain_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """The JSON schema without the OpenAI-only keys Gemini Live does not take."""
    return {k: (_plain_schema(v) if isinstance(v, dict) else v) for k, v in schema.items()
            if k not in ("additionalProperties", "strict")}


def _live_tool(agent: "LiveCallAgent", name: str, description: str, parameters: dict[str, Any]) -> Any:
    async def handler(raw_arguments: dict[str, object], context: RunContext) -> str:
        return await agent._tool(name, dict(raw_arguments))

    return function_tool(handler, raw_schema={"name": name, "description": description, "parameters": parameters})


class LiveCallAgent(Agent):
    """Gemini Live speaks and listens; the engine's tools record what is found out."""

    def __init__(self, state: ConversationState, instructions: str, call_log: CallLog, ending: "CallEnding",
                 timings: LiveCallTimings):
        super().__init__(instructions=instructions, tools=kind_tools(self, state))
        self.state = state
        self.call_log = call_log
        self.ending = ending
        self.timings = timings
        self.end_reason: str | None = None  # set once end_conversation is accepted
        # An end_conversation refused only because no outcome was set yet; the call ends as soon
        # as the outcome comes (call d179, 5 Dec: it said goodbye, set the outcome late, and the
        # line stayed open to the time cap).
        self.pending_end: str | None = None

    async def _tool(self, name: str, arguments: dict[str, Any]) -> str:
        if name == "end_conversation" and self.ending.question_unanswered(self.timings.unanswered_wait_s):
            # A call must not end on a question nobody could answer (call f76b, 5 Dec).
            result = ("Refused: you just asked them something and they have not answered yet. "
                      "Wait for their answer, then end the call.")
            self.call_log.data["tools"].append({"t": self.call_log.t(), "name": name, "arguments": arguments,
                                                "result": result})
            log.info("tool %s %s -> %s", name, arguments, result)
            return result
        result = call_tool(self.state, name, arguments)
        # A fact may be recorded a moment before their words are transcribed: keep checking.
        waited = 0.0
        while (name == "record_fact" and result.startswith("Refused: the other person has not said that")
               and waited < self.timings.quote_wait_s):
            await asyncio.sleep(self.timings.quote_poll_s)
            waited += self.timings.quote_poll_s
            result = call_tool(self.state, name, arguments)
        if name == "end_conversation" and result.startswith("Refused: call set_outcome first"):
            self.pending_end = str(arguments.get("reason", "")).strip() or "ended once the outcome was set"
        if (name == "end_conversation" and result.startswith("Refused: they are taking part")
                and (self.ending.closing_line_given() or self.ending.replied())):
            # Never block the hang-up once the goodbye has been said (call e987, 4 Dec: refused
            # twice for a fact the transcript already held, so it said goodbye four times).
            # Like LiveKit's EndCallTool, which never refuses; the verifier takes any missing
            # fact from the transcript after the call.
            self.call_log.event("end_accepted_after_goodbye", missing=list(self.state.missing_required))
            self.state.end(str(arguments.get("reason", "")).strip() or "ended after the goodbye")
            result = "Ending the conversation."
        ending = name == "end_conversation" and self.state.ended
        if ending:
            # Gemini Live may send end_conversation before the record_fact of the same turn
            # (audition call 1, 4 Dec: "not available" was lost). Keep the call open for facts
            # until the goodbye has been spoken; the hang-up ends it for good.
            self.end_reason = self.state.end_reason
            self.state.ended, self.state.end_reason = False, None
            self.ending.on_end()
        self.call_log.data["tools"].append({"t": self.call_log.t(), "name": name, "arguments": arguments,
                                            "result": result})
        log.info("tool %s %s -> %s", name, arguments, result)
        if name == "record_fact" and result.startswith("Recorded") and self.call_log.notify:
            self.call_log.notify("call.fact", {"name": arguments.get("name"), "value": arguments.get("value"),
                                               "said_as": arguments.get("said_as"), "live": True})
        if ending:
            return await self._end_result(result)
        if name == "set_outcome" and result.startswith("Outcome set") and self.pending_end:
            reason, self.pending_end = self.pending_end, None
            self.call_log.event("end_after_late_outcome")
            return await self._tool("end_conversation", {"reason": reason})
        if name == "set_outcome" and result.startswith("Outcome set") and self.state.outcome in SETTLED:
            # A settled outcome ends the call even if end_conversation never comes (tease test,
            # 4 Dec: "I've cut the call", but it never did). As with LiveKit's EndCallTool, the
            # tool's answer asks for the goodbye; the worker hangs up after it (CallEnding).
            self.ending.on_settled()
            return f"{result} {CUES['settled']}"
        # Gemini Live answers every tool result (Vertex AI cannot mark one silent). When the code can
        # see the agent has already begun replying this turn, the note says so plainly: call f177
        # (5 Dec) spoke twice in a row after a record_fact, and the bank cut the second reply off.
        # Otherwise the general note, sent at once: Gemini often waits for the result before
        # speaking, and holding it back 1.5 s to check added 1.5 s to the reply (call ae31, 5 Dec).
        return f"{result} {CUES['already_replied'] if self.ending.replied() else CUES['after_tool']}"

    async def _end_result(self, result: str) -> str:
        """What end_conversation returns. Gemini Live answers every tool result, and its
        answer to this one is never wanted: on 4 Dec it read a note aloud in English, then
        some English leaked out before being cut. So if the goodbye has begun, the result is
        held until the hang-up and Gemini never gets one. If no goodbye has begun, the result
        asks for one, and that single reply is let through."""
        if await self.ending.goodbye_started(self.timings.goodbye_wait_s):
            try:
                await asyncio.wait_for(self.ending.hung_up.wait(), timeout=self.timings.end_max_wait_s + 5)
            except TimeoutError:
                pass
            return f"{result} {CUES['after_goodbye']}"
        self.ending.allow_goodbye.set()
        self.call_log.event("goodbye_requested")
        return f"{result} {CUES['goodbye_now']}"


def noise_filter(settings: Settings, on_phone: bool, meta: dict[str, Any]) -> tuple[Any, str]:
    """The noise filter for the other side's audio, and its name for the call log.

    BVCTelephony on real phone calls (config.yaml voice.noise_cancellation); a test call may
    turn it off (scripts/call_me.py --noise none). Simulated blood banks join without a phone
    and are never filtered, so their background noise reaches the agent as intended."""
    wanted = meta.get("noise_cancellation") or settings.voice.noise_cancellation
    if not on_phone or wanted == "none":
        return None, "off"
    if noise_cancellation is None:
        return None, "unavailable"
    try:
        return noise_cancellation.BVCTelephony(), "BVCTelephony"
    except Exception as exc:  # noqa: BLE001
        log.warning("Noise cancellation unavailable: %s", exc)
        return None, "unavailable"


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


# The other side of a call: a phone (SIP), or a simulated blood bank, which is an agent
# (LiveKit leaves agents out by default, in both the participant wait and the audio input).
OTHER_SIDE_KINDS = [rtc.ParticipantKind.PARTICIPANT_KIND_SIP, rtc.ParticipantKind.PARTICIPANT_KIND_STANDARD,
                    rtc.ParticipantKind.PARTICIPANT_KIND_AGENT]

def reason_name(value: Any) -> str:
    """LiveKit's disconnect reason by name (ROOM_DELETED, PARTICIPANT_REMOVED, ...)."""
    try:
        return rtc.DisconnectReason.Name(value)
    except Exception:  # noqa: BLE001
        return str(value)


def log_disconnects(ctx: JobContext, record: Any) -> None:
    """Record who leaves the room and why, and why this agent was disconnected: the only way
    to tell a hang-up from a dropped connection (concurrency test, 5 Dec)."""
    ctx.room.on("participant_disconnected", lambda p: record(
        "participant_left", identity=p.identity, reason=reason_name(p.disconnect_reason)))
    ctx.room.on("disconnected", lambda reason: record("room_disconnected", reason=reason_name(reason)))


LIVE_LANGUAGES = {Language.TELUGU: "te-IN", Language.HINDI: "hi-IN", Language.ENGLISH: "en-IN"}


TOOL_BEHAVIOURS = {"blocking": gtypes.Behavior.BLOCKING, "non_blocking": gtypes.Behavior.NON_BLOCKING}


def live_model(settings: Settings, record: ConversationRecord, voice: str, set_language: bool = True,
               tool_behaviour: str | None = None) -> Any:
    # The call's language is given to Gemini Live (builder's decision, 4 Dec), to test whether
    # it sharpens Telugu pronunciation and recognition; a call may still switch language.
    language = {"language": LIVE_LANGUAGES[record.language]} if set_language else {}
    # Non-blocking: Gemini speaks while a tool runs, then answers the tool's result as well
    # (duplicate questions, 4 Dec). Blocking: it waits for the result and speaks once.
    behaviour = TOOL_BEHAVIOURS[tool_behaviour or settings.voice.live_tool_behaviour]
    return google.realtime.RealtimeModel(
        model=settings.models.live, vertexai=True, project=settings.models.project,
        location=settings.models.live_location, voice=voice, **language,
        input_audio_transcription=gtypes.AudioTranscriptionConfig(),
        output_audio_transcription=gtypes.AudioTranscriptionConfig(),
        tool_behavior=behaviour,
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
    if meta.get("request_id"):
        poster = EventPoster(settings, meta["request_id"], call_id)
        call_log.notify = poster
        ctx.add_shutdown_callback(poster.aclose)

    await ctx.connect()

    def record_disconnect(name: str, **details: Any) -> None:
        call_log.event(name, **details)
        log.info("%s %s", name, details)

    log_disconnects(ctx, record_disconnect)
    try:
        participant = await asyncio.wait_for(ctx.wait_for_participant(kind=OTHER_SIDE_KINDS),
                                             timeout=timings.join_wait_s)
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

    async def delete_room() -> None:
        await ctx.api.room.delete_room(api.DeleteRoomRequest(room=ctx.room.name))

    async def say_goodbye_word() -> None:
        # Gemini Live often ends the call in the same moment they answer, and its closing line is
        # then its own choice of words: a rule did not stop "…థాంక్స్ అండి." with no goodbye
        # (2 simulated calls, 6 Dec). Ask for the goodbye alone, let that one speech through,
        # and wait for it to finish; if none comes in time, hang up anyway.
        ending.goodbye_word_asked = True
        call_log.event("goodbye_word_requested")
        ending.allow_goodbye.set()
        try:
            session.generate_reply(instructions=CUES["goodbye_word"])
        except Exception as exc:  # noqa: BLE001
            log.warning("Goodbye request: %s", exc)
            ending.allow_goodbye.clear()
            return
        deadline = time.monotonic() + timings.goodbye_word_wait_s
        spoke = False
        while time.monotonic() < deadline:
            if session.agent_state == "speaking":
                spoke = True
            elif spoke:
                break
            await asyncio.sleep(0.1)
        ending.allow_goodbye.clear()
        call_log.event("goodbye_word_spoken" if spoke else "goodbye_word_missing")

    async def hang_up(reason: str, *, goodbye: bool = True) -> None:
        if hanging_up.is_set():
            return
        hanging_up.set()
        if not state.ended:
            state.end(reason)
        if goodbye and ending.needs_goodbye_word():
            await say_goodbye_word()
        call_log.event("hang_up", reason=reason)
        await close_call(delete_room, session.aclose, ending, last_words_s=timings.last_words_s,
                         session_close_s=timings.session_close_s)

    async def hang_up_after_goodbye() -> None:
        # Gemini Live can send end_conversation after the goodbye has finished playing
        # (audition call 2, 4 Dec: the line stayed open), or before it has begun. Wait until
        # a goodbye has begun and the agent has then been quiet for a moment, which also
        # gives a late record_fact time to land; then hang up.
        deadline = time.monotonic() + timings.end_max_wait_s
        quiet_since: float | None = None
        while time.monotonic() < deadline and not hanging_up.is_set():
            if session.agent_state == "speaking" or not ending.goodbye_given():
                quiet_since = None
            elif quiet_since is None:
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= timings.end_quiet_s:
                break
            await asyncio.sleep(0.2)
        await hang_up(agent.end_reason or state.end_reason or "ended")

    async def close_after_settled() -> None:
        # The backstop: once the outcome is settled, hang up after the closing line has played
        # and 1 s of quiet has passed, unless end_conversation takes over or the outcome changes
        # back (they say it is available after all).
        quiet_since: float | None = None
        while not hanging_up.is_set() and not ending.accepted.is_set():
            if state.outcome not in SETTLED:
                ending.settled = False
                call_log.event("settled_close_cancelled")
                return
            if (not ending.closing_line_given() or session.agent_state == "speaking"
                    or session.user_state == "speaking"
                    or ending.question_unanswered(timings.unanswered_wait_s)):
                quiet_since = None
            elif quiet_since is None:
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= timings.end_quiet_s:
                call_log.event("closed_after_settled_outcome")
                await hang_up(f"{state.outcome.value}: closed after the goodbye")
                return
            await asyncio.sleep(0.2)

    ending = CallEnding()
    ending.on_accepted = lambda: asyncio.create_task(hang_up_after_goodbye())
    ending.on_settled_hook = lambda: asyncio.create_task(close_after_settled())

    # A test call may ask for another voice (scripts/call_me.py --voice); otherwise config.yaml decides.
    voice = meta.get("voice") or live_voice(settings, record.language)
    set_language = meta.get("set_language", True)
    call_log.data["voice"] = voice
    call_log.data["language_set"] = LIVE_LANGUAGES[record.language] if set_language else None
    tool_behaviour = meta.get("tool_behaviour") or settings.voice.live_tool_behaviour
    call_log.data["tool_behaviour"] = tool_behaviour
    session = AgentSession(llm=live_model(settings, record, voice, set_language, tool_behaviour),
                           vad=ctx.proc.userdata["vad"])
    agent = LiveCallAgent(state, instructions, call_log, ending, timings)
    opening = OpeningGuard()
    repeat = RepeatGuard()
    timing = {"stopped": None}
    heard_hello = asyncio.Event()
    agent_started = asyncio.Event()  # the agent has begun speaking at least once

    @session.on("user_input_transcribed")
    def _heard(ev: Any) -> None:
        if getattr(ev, "is_final", False) and (text := normalise_transcript((ev.transcript or "").strip())):
            heard_hello.set()
            state.person_said(text)
            ending.person_answered()
            call_log.line("other", text)
            log.info("OTHER: %s", text)

    @session.on("speech_created")
    def _speech(ev: Any) -> None:
        # Every speech and whether it was cut, so a silent stretch can be explained from the log
        # (real calls 6423 and 1623, 6 Dec: on speakerphone the agent's questions went silent).
        handle = ev.speech_handle
        call_log.event("speech_created", source=str(getattr(ev, "source", "")))
        handle.add_done_callback(lambda h: call_log.event("speech_cut") if h.interrupted else None)
        # One opening only: until they speak after the opening has begun, a second speech is
        # a second opening (Gemini answering their hello while the opening asked for is also
        # coming) and is cut before it plays.
        if opening.still_opening:
            opening.speeches += 1
            if opening.speeches > 1:
                ev.speech_handle.interrupt(force=True)
                call_log.event("second_opening_cut")
                log.info("Cut a second opening")
                return
        # A second question straight after a question, with nothing from them in between (RepeatGuard).
        if not ending.accepted.is_set() and repeat.is_repeat(time.monotonic()):
            ev.speech_handle.interrupt(force=True)
            call_log.event("repeat_question_cut")
            log.info("Cut a repeated question")
            return
        # Once the end is accepted, nothing new is said except the one goodbye asked for
        # when none had begun (CallEnding). On the Hindi re-test (4 Dec) Gemini read a note
        # aloud in English after its goodbye; this is the safety net behind _end_result.
        if not ending.accepted.is_set():
            return
        if ending.allow_goodbye.is_set():
            ending.allow_goodbye.clear()
            call_log.event("goodbye_let_through")
            return
        ev.speech_handle.interrupt(force=True)
        call_log.event("speech_after_goodbye_cut")
        log.info("Cut a speech created after the goodbye")

    @session.on("conversation_item_added")
    def _item(ev: Any) -> None:
        item = getattr(ev, "item", None)
        if getattr(item, "role", None) == "assistant" and (
                text := strip_transcript_markers(normalise_transcript((item.text_content or "").strip()))):
            call_log.line("agent", text)
            log.info("AGENT: %s", text)
            ending.agent_said(text)
            repeat.agent_line(text, time.monotonic())

    @session.on("user_state_changed")
    def _user_state(ev: Any) -> None:
        call_log.event(f"other_{getattr(ev, 'new_state', '')}")
        # Their voice starting counts as the hello: the hello's transcript can arrive many
        # seconds late (re-test, 4 Dec: 12 s), which let the opening be asked for twice.
        if getattr(ev, "new_state", None) == "speaking":
            heard_hello.set()
            opening.person_spoke()
            repeat.person_spoke()
        if getattr(ev, "old_state", None) == "speaking":
            timing["stopped"] = time.perf_counter()
            ending.person_stopped_at = time.monotonic()

    @session.on("agent_state_changed")
    def _agent_state(ev: Any) -> None:
        new, old = getattr(ev, "new_state", None), getattr(ev, "old_state", None)
        call_log.event(f"agent_{new}")
        if new == "speaking":
            agent_started.set()
            ending.agent_started_at = time.monotonic()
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
        ending.hung_up.set()
        if not state.ended:
            state.end("the other side hung up")

    async def watch_for_no_reply() -> None:
        # Gemini Live can stop replying: on hold call 1623 (6 Dec, phone on speaker) it said nothing
        # for 40 s while the tester talked, and its session never closed. Once they have stopped and
        # no reply has begun for no_reply_s, ask for a reply once; if none begins in as long again,
        # end the call. The outcome stays unset, so the verifier reports what was said, not a refusal.
        nudged_for: float | None = None  # their stop the reply was asked for
        nudged_at = 0.0
        quiet_since: float | None = None
        while not hanging_up.is_set():
            await asyncio.sleep(timings.quote_poll_s)
            if state.ended or ending.accepted.is_set():
                continue
            busy = session.user_state == "speaking" or session.agent_state in ("speaking", "thinking")
            if state.outcome is not None and ending.said_goodbye():
                # The closing line was said but end_conversation never came (call 5878, 6 Dec): hang up
                # once all is quiet, rather than asking for a reply, which drew a second goodbye.
                if busy:
                    quiet_since = None
                elif quiet_since is None:
                    quiet_since = time.monotonic()
                elif time.monotonic() - quiet_since >= timings.goodbye_hang_up_s:
                    call_log.event("hang_up_after_unended_goodbye")
                    await hang_up("the agent said goodbye", goodbye=False)
                continue
            quiet_since = None
            if busy or not ending.reply_overdue(timings.no_reply_s):
                continue
            if nudged_for != ending.person_stopped_at:
                nudged_for, nudged_at = ending.person_stopped_at, time.monotonic()
                call_log.event("no_reply_nudged")
                log.info("No reply after they stopped: asking for one")
                try:
                    session.generate_reply(instructions=CUES["no_reply"])
                except Exception as exc:  # noqa: BLE001
                    log.warning("No-reply request: %s", exc)
            elif time.monotonic() - nudged_at >= timings.no_reply_s:
                call_log.event("no_reply_hang_up")
                await hang_up("no reply from the agent", goodbye=False)

    def _left(p: Any) -> None:
        # The other side hung up: close the line and the model session ourselves, with the time limit.
        # LiveKit's own close waited on the Gemini session for 2 min (hold call 1623, 6 Dec) and the
        # result came only after the time cap.
        if p.identity == participant.identity and not hanging_up.is_set():
            asyncio.create_task(hang_up("the other side hung up", goodbye=False))

    ctx.room.on("participant_disconnected", _left)

    async def enforce_time_cap() -> None:
        await asyncio.sleep(max(0.0, record.time_cap_seconds - state.seconds_elapsed))
        if not hanging_up.is_set():
            await hang_up("time cap reached", goodbye=False)

    log.info("Voice: %s", voice)
    filter_, filter_name = noise_filter(settings, on_phone, meta)
    call_log.data["noise_cancellation"] = filter_name
    log.info("Noise cancellation: %s", filter_name)
    await session.start(agent=agent, room=ctx.room, room_options=room_io.RoomOptions(
        audio_input=room_io.AudioInputOptions(noise_cancellation=filter_),
        participant_kinds=OTHER_SIDE_KINDS, participant_identity=participant.identity,
        close_on_disconnect=False))
    # A phone is answered with a hello, and a simulated blood bank picks up the same way
    # (voice/facility_worker.py), so both get the same one-opening handling.
    try:
        await asyncio.wait_for(heard_hello.wait(), timeout=timings.hello_wait_s)
        call_log.event("heard_hello")
        heard = True
    except TimeoutError:
        call_log.event("no_hello")
        heard = False
    asyncio.create_task(enforce_time_cap())
    # One trigger for the opening, as voice platforms do it ("wait for user": Vapi's
    # assistant-waits-for-user, Retell's user-first start). If they said hello, Gemini Live
    # answers it by itself and that answer is the opening; asking as well opened the call
    # twice (4 Dec, twice). Ask only if it has not begun opening_self_start_s after they
    # STOPPED speaking (timing from when they started was the 4 Dec tease-test bug).
    if heard:
        while not agent_started.is_set() and not hanging_up.is_set():
            stopped = ending.person_stopped_at
            quiet_for = time.monotonic() - stopped if stopped is not None else 0.0
            if session.user_state != "speaking" and quiet_for >= timings.opening_self_start_s:
                break
            await asyncio.sleep(0.1)
    if agent_started.is_set():
        call_log.event("opening_by_model")
    elif not hanging_up.is_set():
        call_log.event("opening_requested")
        session.generate_reply(instructions=CUES["connected"])
    asyncio.create_task(watch_for_no_reply())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if len(sys.argv) == 1:
        sys.argv.append("dev")
    cli.run_app(server)
