"""Hold a call by typing, with no phone or audio.

Adapted from AgentHire's `voice/text_mode.py`, with the model calls moved to Gemini
(backend/llm.py). The same instructions, status note, tools and state as a phone
call, so most behaviour can be tried and evaluated without dialling anyone. The
voice worker and the evals run every turn through `TextConversation`, so text
evals exercise exactly what runs on a call.

Interactive use, from the repository root:

    uv run python -m voice.text_mode --language te --group "O negative" \\
        --component "packed red blood cells" --units 2

Type what the blood bank says; an empty line or Ctrl+C ends the call.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable
from typing import Any

from backend.llm import Gemini
from backend.models import ConversationRecord, EventType, Language
from backend.settings import Settings, get_settings
from backend.text_match import says_goodbye
from voice.engine.kinds import build_record
from voice.engine.opening_check import check_opening
from voice.engine.prompt import CUES, build_instructions
from voice.engine.speech_text import (
    clean_for_speech,
    drop_repeated_question,
    in_wrong_script,
    is_unclear,
    keep_final_draft,
    normalise_transcript,
    strip_leaked_tool_text,
)
from voice.engine.state import ConversationState, Emit
from voice.engine.tools import call_tool, tool_specs

MAX_TOOL_ROUNDS = 5  # model calls per turn, so a looping model cannot stall a call
CLOSING_TURNS = 2    # agent turns allowed once there is nothing left to find out
CONNECTED_CUE = "The call has just connected. Say your first turn now."


def _ignore(_: EventType, __: dict[str, Any]) -> None:
    pass


class TextConversation:
    """One call driven turn by turn with text.

    `start()` returns the agent's opening; `reply(text)` takes what the other side
    said and returns the agent's answer, or None once the call has ended. Tool calls
    are run between model calls within a turn.
    """

    def __init__(self, record: ConversationRecord, *, settings: Settings | None = None, client: Any = None,
                 emit: Emit = _ignore, clock: Callable[[], float] = time.monotonic,
                 on_tool: Callable[[str, dict[str, Any], str], None] | None = None,
                 verify_opening: bool = True, model: str | None = None):
        self.settings = settings or get_settings()
        self.client = client or Gemini(self.settings)
        self.model = model or self.settings.models.conversation
        self.emit = emit
        self.on_tool = on_tool
        self.verify_opening = verify_opening
        self.state = ConversationState(record, emit=emit, clock=clock,
                                       gender_for=lambda language: self.settings.voice.gender_for(language.value))
        self.instructions = build_instructions(record, self.settings.voice.gender_for(record.language.value))
        self.tools = tool_specs(self.state)
        self.history: list[dict[str, Any]] = []
        self.last_agent_text = ""  # what the agent last said, to catch a repeated question
        self._pending_opening: dict[str, Any] | None = None
        self.unclear_turns = 0  # unclear lines in a row
        self.silent_turns = 0   # silences in a row
        self.turns_with_nothing_left = 0  # agent turns since there was nothing left to find out
        self._outcome_counted: Any = None  # the outcome those turns were counted for
        self.usage: list[dict[str, int]] = []  # token usage per model call, for the cost panel
        # Set by a runner that speaks as the reply streams (the voice worker): called with each
        # piece of the turn's first reply as the model writes it.
        self.on_text: Callable[[str], None] | None = None

    @property
    def ended(self) -> bool:
        return self.state.ended

    def start(self, *, announce: bool = True) -> str:
        """Prepare the opening, check it, and regenerate it once if it fails the check.

        On a phone call this runs while the phone is ringing, with `announce=False`;
        the worker calls `opening_spoken()` once the opening is actually said, so the
        transcript never shows an opening nobody heard.
        """
        self.emit(EventType.CONVERSATION_STARTED, {"kind": self.state.record.kind,
                                                   "language": self.state.record.language.value})
        started = time.perf_counter()
        history_before = len(self.history)
        text = self._turn({"role": "system", "content": CONNECTED_CUE}, announce=False)
        # The opening is checked only on the phone, where the ringing hides the time it takes.
        if self.verify_opening and text and self.state.kind.channel == "phone":
            result = check_opening(text, self.state.record, self.state.kind,
                                   client=self.client, model=self.model)
            retried = False
            if not result.ok:
                # Drop the failed opening and ask once more, saying what was wrong.
                del self.history[history_before:]
                self.last_agent_text = ""
                text = self._turn({"role": "system", "content": f"{CONNECTED_CUE} {result.feedback()}"},
                                  announce=False) or text
                retried = True
            self.emit(EventType.OPENING_CHECKED, {"missing": result.missing, "broken": result.broken,
                                                  "regenerated": retried})
        # The opening is not a reply: the next turn is the second.
        self.state.opened, self.state.replies = True, 0
        self._pending_opening = {"text": text, "response_ms": round((time.perf_counter() - started) * 1000)}
        if announce:
            self.opening_spoken()
        return text

    def opening_spoken(self) -> None:
        """Record the opening in the transcript, once it has actually been said."""
        if self._pending_opening and self._pending_opening["text"]:
            self.emit(EventType.AGENT_SAID, self._pending_opening)
        self._pending_opening = None

    def restart_clock(self) -> None:
        """Count the time cap from now, for example from when the phone was answered."""
        self.state.restart_clock()

    def reply(self, person_text: str) -> str | None:
        if self.ended:
            return None
        if self.state.seconds_elapsed >= self.state.record.time_cap_seconds:
            self._finish("time cap reached")
            return None
        person_text = normalise_transcript(person_text)
        self.state.person_said(person_text)
        self.emit(EventType.PERSON_SAID, {"text": person_text})
        self.silent_turns = 0
        if (is_unclear(person_text) or in_wrong_script(person_text)) and self.state.nothing_left_to_find:
            # Goodbyes are said: a mumble back just ends the call, as a silence does then.
            self._finish("the conversation was finished")
            return None
        if is_unclear(person_text):
            # Could not be made out: ask once to repeat; after too many in a row, end politely.
            self.unclear_turns += 1
            if self.unclear_turns >= self.settings.turn_taking.unclear_turns_before_ending:
                self.state.closing_reason = "could not make out what they said"
                return self._turn({"role": "user", "content": person_text}, note=CUES["unclear_end"])
            return self._turn({"role": "user", "content": person_text}, note=CUES["unclear"])
        self.unclear_turns = 0
        # A line in the wrong script goes to the model with a note, not back as "please repeat".
        note = CUES["wrong_script"] if in_wrong_script(person_text) else None
        return self._turn({"role": "user", "content": person_text}, note=note)

    def on_silence(self) -> str | None:
        """The other side has gone quiet: check on them; after too many, end politely."""
        if self.ended:
            return None
        if self.state.nothing_left_to_find:
            self._finish("the conversation was finished")
            return None
        self.silent_turns += 1
        if self.silent_turns > self.settings.turn_taking.silence_prompts_before_ending:
            self.state.closing_reason = "the line went quiet"
            return self._turn({"role": "system", "content": CUES["silent_end"]})
        return self._turn({"role": "system", "content": CUES["silent"]})

    def keep_going(self) -> str | None:
        """The agent finished a turn without asking anything and nobody spoke: carry on."""
        if self.ended or self.state.nothing_left_to_find:
            return None
        return self._turn({"role": "system", "content": CUES["keep_going"]})

    def wrap_up(self) -> str | None:
        """Time is nearly up and nothing is being said: tell the agent to close."""
        if self.ended:
            return None
        return self._turn({"role": "system", "content": CUES["wrap_up"]})

    def time_up(self) -> str | None:
        """The time cap is reached: a short goodbye, then the call ends."""
        if self.ended:
            return None
        self.state.closing_reason = "time cap reached"
        return self._turn({"role": "system", "content": CUES["time_up"]})

    def close(self, reason: str) -> None:
        """End from outside, for example when the other side hangs up."""
        if not self.ended:
            self._finish(reason)

    # --- internals ----------------------------------------------------------

    def _turn(self, incoming: dict[str, Any], *, announce: bool = True, note: str | None = None) -> str:
        status = {"role": "system", "content": self.state.status() + (f"\n{note}" if note else "")}
        turn: list[dict[str, Any]] = [incoming]
        spoken: list[str] = []
        started = time.perf_counter()
        for _ in range(MAX_TOOL_ROUNDS):
            # The status note goes right after the other side's latest line, where the
            # model weighs it most (a language switch was missed when it came before).
            message = self.client.stream_turn(
                model=self.model, tools=self.tools,
                messages=[{"role": "system", "content": self.instructions}, *self.history, turn[0], status,
                          *turn[1:]],
                on_text=self.on_text if announce and not spoken else None)
            if message.usage:
                self.usage.append(message.usage)
            content = clean_for_speech(keep_final_draft(strip_leaked_tool_text(message.content or "")))
            # Only the first thing the model says in a turn is spoken. Asked again
            # after its tool calls, it tends to repeat itself.
            if content and not spoken:
                spoken.append(content)
            calls = message.tool_calls or []
            turn.append(_assistant_message(content, calls, message.raw_parts))
            if not calls:
                break
            refused = False
            for call in calls:
                result = call_tool(self.state, call.function.name, call.function.arguments)
                refused = refused or result.startswith("Refused")
                if self.on_tool:
                    self.on_tool(call.function.name, _parse(call.function.arguments), result)
                turn.append({"role": "tool", "tool_call_id": call.id, "name": call.function.name,
                             "content": result})
            if self.state.ended:
                break
            # Ask the model again only if it has not spoken yet, or a tool call
            # was refused and it may need to correct itself.
            if spoken and not refused:
                break
        if self.state.ended and not spoken:
            # Ended without a word: ask for the goodbye, as the live worker does (CUES goodbye_now),
            # so text evals see the same closing a phone call would.
            message = self.client.stream_turn(
                model=self.model, tools=[],
                messages=[{"role": "system", "content": self.instructions}, *self.history, *turn,
                          {"role": "system", "content": CUES["goodbye_now"]}])
            goodbye = clean_for_speech(keep_final_draft(strip_leaked_tool_text(message.content or "")))
            if goodbye:
                spoken.append(goodbye)
                turn.append({"role": "assistant", "content": goodbye})
        elif self.state.ended and not says_goodbye(spoken[-1]):
            # The closing line had no goodbye: ask for the goodbye alone, as the live worker does
            # before hanging up (CUES goodbye_word).
            message = self.client.stream_turn(
                model=self.model, tools=[],
                messages=[{"role": "system", "content": self.instructions}, *self.history, *turn,
                          {"role": "system", "content": CUES["goodbye_word"]}])
            goodbye = clean_for_speech(keep_final_draft(strip_leaked_tool_text(message.content or "")))
            if goodbye:
                spoken.append(goodbye)
                turn.append({"role": "assistant", "content": goodbye})
        self.history.extend(turn)

        text = drop_repeated_question(" ".join(spoken), self.last_agent_text)
        if text:
            self.last_agent_text = text
        if self.state.outcome != self._outcome_counted:
            self._outcome_counted, self.turns_with_nothing_left = self.state.outcome, 0
        if self.state.nothing_left_to_find and "set_outcome" in self.state.kind.tools:
            # Once there is nothing left to find out, allow a short goodbye, then hang up.
            self.turns_with_nothing_left += 1
            if self.turns_with_nothing_left >= CLOSING_TURNS and not self.state.closing_reason:
                self.state.closing_reason = "the conversation was finished"
        if text and announce:
            self.emit(EventType.AGENT_SAID, {"text": text,
                                             "response_ms": round((time.perf_counter() - started) * 1000)})
        self.state.after_agent_reply()
        if self.state.ended:
            self._finish(self.state.end_reason or "ended")
        return text

    def _finish(self, reason: str) -> None:
        if not self.state.ended:
            self.state.end(reason)
        self.emit(EventType.CONVERSATION_ENDED, {"reason": self.state.end_reason})


def _parse(arguments: str) -> dict[str, Any]:
    try:
        return json.loads(arguments or "{}")
    except json.JSONDecodeError:
        return {}


def _assistant_message(content: str | None, calls: list[Any], raw_parts: list[Any] | None = None) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": content or ""}
    if calls:
        message["tool_calls"] = [
            {"id": c.id, "type": "function",
             "function": {"name": c.function.name, "arguments": c.function.arguments}}
            for c in calls
        ]
    if raw_parts:
        # Gemini's own parts, sent back as is on later turns (thought signatures).
        message["_gemini_parts"] = raw_parts
    return message


# --- command line -----------------------------------------------------------

def availability_record(settings: Settings, language: Language, *, group: str, component: str, units: str,
                        facility: str = "", area: str = "") -> ConversationRecord:
    shareable = {"blood group": group, "component": component, "units needed": units}
    if facility:
        shareable["blood bank being called"] = facility
    if area:
        shareable["where the patient is"] = area
    return build_record("blood_bank_availability", language, time_cap_seconds=settings.calls.time_cap_s,
                        wrap_up_at_seconds=settings.calls.wrap_up_s, shareable=shareable)


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Hold a LifeCall blood-bank call by typing.")
    parser.add_argument("--language", default="te", choices=[lang.value for lang in Language])
    parser.add_argument("--group", default="O negative")
    parser.add_argument("--component", default="packed red blood cells")
    parser.add_argument("--units", default="2")
    parser.add_argument("--facility", default="", help="The blood bank's name, as said on the call")
    parser.add_argument("--area", default="", help="Where the patient is")
    parser.add_argument("--model", default=None, help="Override the conversation model")
    args = parser.parse_args(argv)

    settings = get_settings()
    record = availability_record(settings, Language(args.language), group=args.group, component=args.component,
                                 units=args.units, facility=args.facility, area=args.area)

    def show_tool(name: str, arguments: dict[str, Any], result: str) -> None:
        print(f"    [{name} {json.dumps(arguments, ensure_ascii=False)} -> {result}]", flush=True)

    conversation = TextConversation(record, settings=settings, on_tool=show_tool, model=args.model)
    print(f"AGENT:  {conversation.start()}", flush=True)
    try:
        while not conversation.ended:
            line = input("BANK:   ").strip()
            if not line:
                conversation.close("ended by the tester")
                break
            answer = conversation.reply(line)
            if answer:
                print(f"AGENT:  {answer}", flush=True)
    except (KeyboardInterrupt, EOFError):
        conversation.close("ended by the tester")

    state = conversation.state
    print("\n--- result")
    print(f"ended:    {state.end_reason}")
    print(f"outcome:  {state.outcome.value if state.outcome else 'not set'}")
    print(f"do not call: {state.do_not_call}")
    for fact in state.facts.values():
        print(f"fact:     {fact.name} = {fact.value}   (said: {fact.said_as})")
    if state.missing_required:
        print(f"missing:  {', '.join(state.missing_required)}")


if __name__ == "__main__":
    main()
