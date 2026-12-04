"""No-network tests for TextConversation on a fake Gemini client."""

from __future__ import annotations

import json

from backend.llm import ToolCall, TurnResult
from backend.models import EventType, Language, Outcome
from backend.settings import get_settings
from voice.text_mode import TextConversation, availability_record


class FakeGemini:
    """Plays back scripted turns, and records what it was sent."""

    def __init__(self, turns: list[TurnResult], opening_checks: list[dict] | None = None):
        self.turns = list(turns)
        self.opening_checks = list(opening_checks or [{"missing": [], "broken": []}])
        self.sent: list[list[dict]] = []

    def stream_turn(self, *, model, messages, tools, on_text=None, thinking_level=None) -> TurnResult:
        self.sent.append(messages)
        result = self.turns.pop(0)
        if on_text and result.content:
            on_text(result.content)
        return result

    def json(self, **_) -> dict:
        return self.opening_checks.pop(0)


def say(text: str) -> TurnResult:
    return TurnResult(content=text, tool_calls=None)


def tools(*calls: tuple[str, dict]) -> TurnResult:
    return TurnResult(content=None, tool_calls=[ToolCall(id=f"c{i}", name=n, arguments=json.dumps(a))
                                                for i, (n, a) in enumerate(calls)])


def conversation(turns, opening_checks=None):
    events: list[tuple[EventType, dict]] = []
    record = availability_record(get_settings(), Language.ENGLISH, group="O negative",
                                 component="packed red blood cells", units="2")
    convo = TextConversation(record, client=FakeGemini(turns, opening_checks),
                             emit=lambda t, p: events.append((t, p)))
    return convo, events


def test_opening_then_a_turn_with_tool_calls() -> None:
    # Gemini returns the spoken reply and its tool calls in one response.
    reply_with_tools = tools(("record_fact", {"name": "available", "value": "yes", "said_as": "yes we have it"}),
                             ("set_outcome", {"outcome": "available"}))
    reply_with_tools.content = "Good. Could you keep two units aside for the patient?"
    convo, events = conversation([
        say("Hello, I am calling about an urgent need for O negative packed red blood cells. Do you have any?"),
        reply_with_tools,
    ])
    opening = convo.start()
    assert "O negative" in opening
    answer = convo.reply("yes we have it")
    assert answer == "Good. Could you keep two units aside for the patient?"
    assert convo.state.outcome is Outcome.AVAILABLE and convo.state.facts["available"].value == "yes"
    assert EventType.OPENING_CHECKED in [t for t, _ in events]


def test_the_assistant_turn_keeps_gemini_raw_parts_for_the_next_request() -> None:
    turn = TurnResult(content="Do you have O negative?", tool_calls=None, raw_parts=["RAW"])
    convo, _ = conversation([turn])
    convo.start()
    assert convo.history[-1]["_gemini_parts"] == ["RAW"]


def test_a_failed_opening_is_regenerated_once_with_feedback() -> None:
    convo, events = conversation(
        [say("Hello, this is Ravi from the hospital."), say("Hello, I am calling about O negative blood.")],
        opening_checks=[{"missing": [1], "broken": [1]}])
    opening = convo.start()
    assert opening == "Hello, I am calling about O negative blood."
    checked = next(p for t, p in events if t is EventType.OPENING_CHECKED)
    assert checked["regenerated"] is True and checked["broken"]
    feedback = convo.client.sent[1][-2]["content"] + convo.client.sent[1][-1]["content"]
    assert "must not" in feedback.lower()


def test_status_note_follows_the_other_sides_line() -> None:
    convo, _ = conversation([say("Hello, do you have O negative?"), say("How many units?")])
    convo.start()
    convo.reply("yes")
    sent = convo.client.sent[-1]
    assert sent[-2] == {"role": "user", "content": "yes"}
    assert sent[-1]["role"] == "system" and "Still to find out" in sent[-1]["content"]


def test_malayalam_and_kannada_letters_in_telugu_become_telugu() -> None:
    """Noisy-line call B (4 Dec): Gemini Live wrote "negative" with a Malayalam syllable."""
    from voice.engine.speech_text import normalise_transcript

    malayalam_ne = "\u0d28\u0d46"                     # Malayalam "ne"
    assert normalise_transcript("\u0c13 " + malayalam_ne + "\u0c17\u0c1f\u0c3f\u0c35\u0c4d") == \
        "\u0c13 \u0c28\u0c46\u0c17\u0c1f\u0c3f\u0c35\u0c4d"   # Telugu "O negative"
    assert normalise_transcript("\u0cb9\u0cbe") == "\u0c39\u0c3e"   # Kannada "haa" -> Telugu
    assert normalise_transcript("O negative \u0939\u0948") == "O negative \u0939\u0948"  # Hindi untouched