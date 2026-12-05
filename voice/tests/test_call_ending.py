"""Tests for how a live call ends (voice/worker.py CallEnding): no network, no LiveKit room."""

from __future__ import annotations

import asyncio
import time

from voice.worker import CallEnding

# Longer than one tick of time.monotonic() on Windows (about 15.6 ms): with 10 ms, two readings
# were sometimes equal and an 'after' check failed at random.
TICK = 0.05


def test_goodbye_counts_only_if_the_agent_spoke_after_they_stopped() -> None:
    """Noisy-line call B (4 Dec): the goodbye began 2 s before their transcript arrived,
    so timing uses their voice stopping, not the transcript."""
    ending = CallEnding()
    assert not ending.replied()
    ending.agent_started_at = 10.0
    assert ending.replied()                 # spoke and they have not spoken since
    ending.person_stopped_at = 12.0
    assert not ending.replied()             # they spoke after the agent
    ending.agent_started_at = 12.4
    assert ending.replied()                 # the goodbye began after they stopped


def test_waits_briefly_for_a_goodbye_to_begin() -> None:
    async def run() -> tuple[bool, bool]:
        late = CallEnding()
        late.person_stopped_at = time.monotonic()

        async def start_speaking() -> None:
            await asyncio.sleep(0.2)
            late.agent_started_at = time.monotonic()

        asyncio.get_running_loop().create_task(start_speaking())
        began = await late.goodbye_started(1.0)
        silent = CallEnding()
        silent.person_stopped_at = time.monotonic()
        return began, await silent.goodbye_started(0.3)

    began, silent = asyncio.run(run())
    assert began and not silent


def test_accepting_the_end_runs_the_hang_up_hook_once_set() -> None:
    ending = CallEnding()
    calls: list[str] = []
    ending.on_accepted = lambda: calls.append("hang up")
    ending.on_end()
    assert ending.accepted.is_set() and calls == ["hang up"]


# --- the opening and the closing (industry patterns: one opening trigger; goodbye, then hang up) ---

def test_only_one_opening_until_they_answer_it() -> None:
    """Tease test (4 Dec): Gemini answered the hello and the requested opening also played."""
    from voice.worker import OpeningGuard

    guard = OpeningGuard()
    guard.person_spoke()                      # their "Hello" before any opening: still opening
    assert guard.still_opening
    guard.speeches += 1                       # the opening
    guard.speeches += 1                       # a second one: the worker cuts it (speeches > 1)
    assert guard.still_opening and guard.speeches > 1
    guard.person_spoke()                      # they answer the opening: normal conversation
    assert not guard.still_opening


def test_closing_line_is_a_reply_to_their_latest_words_that_is_not_a_question() -> None:
    """Judged by shape, not goodbye words, so it holds in Telugu, Hindi and English."""
    ending = CallEnding()
    ending.agent_said("\u0c07\u0c26\u0c3f \u0c2c\u0c4d\u0c32\u0c21\u0c4d \u0c2c\u0c4d\u0c2f\u0c3e\u0c02\u0c15\u0c4d \u0c15\u0c26\u0c3e?")  # "this is the blood bank, right?"
    assert not ending.closing_line_given()    # a question: still waiting for an answer
    ending.person_stopped_at = time.monotonic()
    assert not ending.closing_line_given()    # they spoke after it: no reply yet
    time.sleep(TICK)
    ending.agent_said("\u0c38\u0c30\u0c47 \u0c05\u0c02\u0c21\u0c3f, \u0c25\u0c3e\u0c02\u0c15\u0c4d\u0c38\u0c4d. \u0c09\u0c02\u0c1f\u0c3e\u0c28\u0c41.")  # "OK, thanks. Bye."
    assert ending.closing_line_given()


def test_a_settled_outcome_starts_the_close_once() -> None:
    ending = CallEnding()
    started: list[str] = []
    ending.on_settled_hook = lambda: started.append("close")
    ending.on_settled()
    ending.on_settled()
    assert started == ["close"]
    ending.settled = False                    # the outcome changed back; a new settle starts it again
    ending.on_settled()
    assert started == ["close", "close"]

def test_a_goodbye_counts_even_if_they_speak_after_it() -> None:
    """Call e987 (4 Dec): their voice after the goodbye made the worker ask for another one."""
    ending = CallEnding()
    ending.agent_said("\u0c38\u0c30\u0c47 \u0c05\u0c02\u0c21\u0c3f, thanks. \u0c09\u0c02\u0c1f\u0c3e\u0c28\u0c41.")  # a closing
    time.sleep(TICK)
    ending.person_stopped_at = time.monotonic()   # they said something after it
    assert not ending.replied() and not ending.closing_line_given()
    assert ending.goodbye_given()
    ending.agent_said("O negative \u0c09\u0c02\u0c26\u0c3e?")                       # a question is not a goodbye
    ending.person_stopped_at = time.monotonic() + 1
    assert not ending.goodbye_given()

def test_an_unanswered_question_holds_the_call_open() -> None:
    """Call f76b (5 Dec): it asked "how many units?" and hung up 2.6 s later."""
    ending = CallEnding()
    ending.agent_said("O negative \u0c0e\u0c28\u0c4d\u0c28\u0c3f units \u0c09\u0c28\u0c4d\u0c28\u0c3e\u0c2f\u0c3f?")
    assert ending.question_unanswered(8.0)
    ending.agent_said("\u0c38\u0c30\u0c47 \u0c05\u0c02\u0c21\u0c3f, \u0c25\u0c3e\u0c02\u0c15\u0c4d\u0c38\u0c4d.")  # a goodbye does not answer it
    assert ending.question_unanswered(8.0)
    assert not ending.question_unanswered(0.0)                           # after the wait, it no longer holds
    ending.person_answered()
    assert not ending.question_unanswered(8.0)


def test_their_voice_starting_does_not_answer_the_question() -> None:
    """Call f26a (6 Dec): the bank began answering "what must the family bring?", their voice
    starting cleared the question, and the agent said goodbye over the answer and hung up. Only
    their transcribed words answer it, and a long answer holds the call from when they stop."""
    ending = CallEnding()
    ending.agent_said("ఫ్యామిలీ ఏం "
                      "తీసుకురావాలి?")
    ending.question_since -= 7.5                    # they talked for a while after the question
    ending.person_stopped_at = time.monotonic()     # and have just stopped; no transcript yet
    assert ending.question_unanswered(8.0)
    ending.person_answered()                        # their words arrive
    assert not ending.question_unanswered(8.0)

def _hold_agent():
    from backend.models import Language
    from backend.settings import get_settings
    from voice.engine.kinds import build_record
    from voice.engine.state import ConversationState
    from voice.worker import CallLog, LiveCallAgent

    settings = get_settings()
    record = build_record("hold_request", Language.TELUGU, time_cap_seconds=180, wrap_up_at_seconds=150,
                          shareable={"blood group": "O negative", "component": "packed red blood cells"})
    state = ConversationState(record, emit=lambda *a: None)
    ending = CallEnding()
    timings = settings.turn_taking.live.model_copy(update={"goodbye_wait_s": TICK, "end_max_wait_s": TICK})
    return LiveCallAgent(state, "", CallLog("c_test", {}), ending, timings), state, ending


def test_a_hold_call_is_offered_the_hold_outcomes_and_facts() -> None:
    """Call d179 (5 Dec): typed-in tool descriptions offered a hold call the availability outcomes."""
    agent, _, _ = _hold_agent()
    schemas = {t.info.name: t.info.raw_schema for t in agent.tools}
    assert set(schemas) == {"record_fact", "set_outcome", "mark_do_not_call", "end_conversation"}
    outcomes = schemas["set_outcome"]["parameters"]["properties"]["outcome"]["enum"]
    assert "hold_confirmed" in outcomes and "available" not in outcomes
    assert "units_held" in schemas["record_fact"]["parameters"]["properties"]["name"]["enum"]
    assert "additionalProperties" not in str(schemas)


def test_an_end_refused_for_a_missing_outcome_happens_once_the_outcome_is_set() -> None:
    """Call d179 (5 Dec): goodbye said, end refused (no outcome), outcome set later, line left open."""
    agent, state, ending = _hold_agent()

    async def run() -> str:
        ending.last_agent_line, ending.last_agent_line_at = "ok, bye", time.monotonic()  # the goodbye was said
        ending.hung_up.set()
        refused = await agent._tool("end_conversation", {"reason": "hold confirmed"})
        assert refused.startswith("Refused: call set_outcome first") and agent.pending_end
        state.person_said("yes, two units for two hours, keep aside")
        return await agent._tool("set_outcome", {"outcome": "hold_confirmed"})

    result = asyncio.run(run())
    assert result.startswith("Ending the conversation") and ending.accepted.is_set()
    assert agent.end_reason == "hold confirmed" and agent.pending_end is None


def test_transcript_markers_are_not_lines() -> None:
    """Call f1db (5 Dec): Gemini Live's transcript held "<no speech>{pause}", which was never spoken."""
    from voice.engine.speech_text import strip_transcript_markers
    assert strip_transcript_markers("<no speech>{pause}") == ""
    assert strip_transcript_markers("ok {pause} then") == "ok then"


# --- hanging up: the line first, then the model session (5 Dec: ~13 s of dead air on every call) ---

def test_the_line_closes_before_the_model_session_and_a_slow_close_does_not_hold_it() -> None:
    from voice.worker import close_call
    order: list[str] = []

    async def delete_room() -> None:
        order.append("line closed")

    async def slow_session_close() -> None:
        order.append("session closing")
        await asyncio.sleep(10)  # Gemini's close waited on a cut reply

    ending = CallEnding()

    async def run() -> float:
        start = time.monotonic()
        await close_call(delete_room, slow_session_close, ending, last_words_s=TICK, session_close_s=TICK * 3)
        return time.monotonic() - start

    took = asyncio.run(run())
    assert order == ["line closed", "session closing"]
    assert ending.hung_up.is_set() and took < 1.0


# --- after a tool result, the code says whether the agent has already replied (call f177, 5 Dec) ---

def test_a_tool_result_says_already_replying_once_the_agent_has_begun_and_is_never_held_back() -> None:
    from voice.engine.prompt import CUES
    agent, state, ending = _hold_agent()
    state.person_said("yes, we can keep two units")
    ending.person_stopped_at = time.monotonic() - 1.0  # apart by more than a Windows clock tick

    async def record() -> tuple[str, float]:
        start = time.monotonic()
        result = await agent._tool("record_fact", {"name": "units_held", "value": "2", "said_as": "two units"})
        return result, time.monotonic() - start

    waiting, took = asyncio.run(record())
    assert waiting.startswith("Recorded") and waiting.endswith(CUES["after_tool"]) and took < 0.5
    ending.agent_started_at = time.monotonic()  # the agent began speaking after they stopped
    speaking, _ = asyncio.run(record())
    assert speaking.endswith(CUES["already_replied"])


def test_a_goodbye_is_asked_for_once_when_the_closing_line_has_none() -> None:
    ending = CallEnding()
    assert not ending.needs_goodbye_word()  # nothing said yet
    ending.agent_said("సరే అండి, డాక్టర్ రిక్విజిషన్ ఫామ్ తీసుకొని రమ్మన్నారు కదా. థాంక్స్ అండి.")
    assert ending.needs_goodbye_word()
    ending.goodbye_word_asked = True
    assert not ending.needs_goodbye_word()  # only once
    said_it = CallEnding()
    said_it.agent_said("సరే అండి, చూసినందుకు thanks. ఉంటానండి.")
    assert not said_it.needs_goodbye_word()


def test_a_reply_is_overdue_only_after_they_stop_and_none_begins() -> None:
    """Hold call 1623 (6 Dec): the agent said nothing for 40 s while the tester talked."""
    ending = CallEnding()
    assert not ending.reply_overdue(6.0)                    # they have not spoken
    ending.person_stopped_at = time.monotonic() - 7.0       # they stopped 7 s ago, no reply since
    assert ending.reply_overdue(6.0) and not ending.reply_overdue(8.0)
    ending.agent_started_at = time.monotonic()              # a reply has begun
    assert not ending.reply_overdue(6.0)


def test_a_closing_line_with_a_goodbye_is_told_apart_from_a_question() -> None:
    """Call 5878 (6 Dec): the agent said "...thanks. untanu." without end_conversation; asking it to reply
    after their "sare" drew a second goodbye. A goodbye line means hang up, not ask for a reply."""
    ending = CallEnding()
    assert not ending.said_goodbye()
    ending.agent_said("సరే అండి. థాంక్స్ "
                      "అండి. ఉంటాను.")
    assert ending.said_goodbye()
    ending.agent_said("ఎన్ని యూనిట్లు "
                      "ఉన్నాయి?")       # a question
    assert not ending.said_goodbye()
