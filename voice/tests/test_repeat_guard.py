"""Tests for RepeatGuard (voice/worker.py): one question per turn of theirs. No network."""

from __future__ import annotations

from voice.worker import RepeatGuard


def test_a_second_speech_right_after_a_question_is_a_repeat() -> None:
    """Judge test call (6 Dec): the same question again 0.4 s after the tool answer."""
    guard = RepeatGuard()
    guard.agent_line("ఇవి అవైలబుల్ ఉన్నాయని చెప్పారు కదా, ఎన్ని units ఉన్నాయి మీ దగ్గర?", now=53.5)
    assert guard.is_repeat(now=53.9)


def test_after_they_speak_or_a_real_silence_it_may_speak_again() -> None:
    guard = RepeatGuard()
    guard.agent_line("Do you have O negative available?", now=10.0)
    assert not guard.is_repeat(now=20.0)  # a re-prompt after a silence
    guard.person_spoke()
    assert not guard.is_repeat(now=10.5)


def test_a_line_that_asked_nothing_lets_the_next_speech_through() -> None:
    """An acknowledgement before a tool call, then the question: both must play."""
    guard = RepeatGuard()
    guard.agent_line("Okay, three units.", now=5.0)
    assert not guard.is_repeat(now=5.4)
    guard.agent_line("Kya yeh available hai ji?\"", now=8.0)
    assert guard.is_repeat(now=8.2)
