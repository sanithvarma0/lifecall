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
    ending.person_spoke()
    assert not ending.question_unanswered(8.0)