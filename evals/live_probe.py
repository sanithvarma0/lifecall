"""Probe Gemini Live without a phone: the call's model, voice, instructions and tools, with the
blood bank's lines typed in as text. Measures what text mode cannot: Live's own behaviour.

    uv run python -m evals.live_probe                       # both tool behaviours
    uv run python -m evals.live_probe --tools blocking

For each line from the blood bank it reports how many separate replies Gemini gave (more than
one is a duplicate, as heard on the 4 Dec calls), the time to its first audio, and the tools it
called. The lines are the builder's from call 1204-163338-e987. Tool results get the same notes
the worker adds; end_conversation is answered at once here (the worker holds it), so replies
after an accepted end are counted separately.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from typing import Any

from google import genai
from google.genai import types

from backend.llm import function_declarations
from backend.settings import get_settings
from voice.engine.prompt import CUES, build_instructions
from voice.engine.state import ConversationState
from voice.engine.tools import call_tool, tool_specs
from voice.worker import LIVE_LANGUAGES, TOOL_BEHAVIOURS, call_record, live_voice

LINES = [
    "హలో",
    "ఏం కావాలి?",
    "ఎన్ని యూనిట్లు కావాలి?",
    "ఒకటే యూనిట్ ఉంది.",
    "లేదు, డీటెయిల్స్ లేకుండా మేము అలా రిజర్వ్ చేసి పెట్టలేము, సారీ.",
]
QUIET_S = 4.0  # no message for this long after a line: Gemini has finished with it


async def probe(behaviour: str, lines: list[str]) -> list[dict[str, Any]]:
    settings = get_settings()
    meta = {"call_id": f"probe-{behaviour}", "kind": "blood_bank_availability", "language": "te",
            "facility": {"name": "Omega Hospital Blood Centre"},
            "need": {"group": "O negative", "component": "packed red blood cells", "units": "2"}}
    record = call_record(settings, meta)
    state = ConversationState(record, gender_for=lambda lang: settings.voice.gender_for(lang.value))
    declarations = function_declarations(tool_specs(state))
    for declaration in declarations:
        declaration.behavior = TOOL_BEHAVIOURS[behaviour]
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=build_instructions(record, settings.voice.gender_for("te")),
        tools=[types.Tool(function_declarations=declarations)],
        output_audio_transcription=types.AudioTranscriptionConfig(),
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(
                voice_name=live_voice(settings, record.language))),
            language_code=LIVE_LANGUAGES[record.language]),
    )
    client = genai.Client(vertexai=True, project=settings.models.project, location=settings.models.live_location)
    queue: asyncio.Queue = asyncio.Queue()
    turns: list[dict[str, Any]] = []

    async with client.aio.live.connect(model=settings.models.live, config=config) as session:
        async def read() -> None:
            while True:
                async for message in session.receive():
                    await queue.put((time.monotonic(), message))

        reader = asyncio.create_task(read())
        try:
            for line in lines:
                state.person_said(line)
                sent = time.monotonic()
                await session.send_client_content(
                    turns=types.Content(role="user", parts=[types.Part(text=line)]), turn_complete=True)
                turn = {"line": line, "replies": [], "first_audio_s": None, "tools": []}
                current: list[str] = []
                while True:
                    try:
                        at, message = await asyncio.wait_for(queue.get(), timeout=QUIET_S)
                    except TimeoutError:
                        break
                    content = message.server_content
                    if content and content.model_turn and turn["first_audio_s"] is None and any(
                            p.inline_data for p in content.model_turn.parts or []):
                        turn["first_audio_s"] = round(at - sent, 2)
                    if content and content.output_transcription and content.output_transcription.text:
                        current.append(content.output_transcription.text)
                    if content and content.turn_complete:
                        if "".join(current).strip():
                            turn["replies"].append("".join(current).strip())
                        current = []
                    if message.tool_call:
                        responses = []
                        for call in message.tool_call.function_calls or []:
                            result = call_tool(state, call.name, dict(call.args or {}))
                            turn["tools"].append(f"{call.name} {dict(call.args or {})} -> {result[:60]}")
                            note = CUES["after_goodbye"] if result == "Ending the conversation." else CUES["after_tool"]
                            responses.append(types.FunctionResponse(id=call.id, name=call.name,
                                                                    response={"output": f"{result} {note}"}))
                        await session.send_tool_response(function_responses=responses)
                if "".join(current).strip():
                    turn["replies"].append("".join(current).strip())
                turns.append(turn)
                if state.ended:
                    break
        finally:
            reader.cancel()
    return turns


def audible(reply: str) -> bool:
    return bool(reply) and not reply.startswith("<no")


def repeats_inside(reply: str) -> bool:
    """The same sentence said twice within one reply."""
    import re

    sentences = [s.strip() for s in re.split(r"(?<=[.?!।])", reply) if len(s.strip()) > 8]
    return len(sentences) != len(set(sentences))


def audible_duplicates(turns: list[dict[str, Any]]) -> int:
    count = 0
    for t in turns:
        spoken = [r for r in t["replies"] if audible(r)]
        count += max(0, len(spoken) - 1) + sum(repeats_inside(r) for r in spoken)
    return count


def show(behaviour: str, turns: list[dict[str, Any]]) -> None:
    duplicates = audible_duplicates(turns)
    audio = [t["first_audio_s"] for t in turns if t["first_audio_s"] is not None]
    median = sorted(audio)[len(audio) // 2] if audio else None
    print(f"\n=== tools {behaviour}: {duplicates} duplicate replies; first audio median {median} s; "
          f"per line {audio}")
    for t in turns:
        print(f"BANK:  {t['line']}")
        for tool in t["tools"]:
            print(f"       [{tool}]")
        for i, reply in enumerate(t["replies"]):
            print(f"AGENT{'' if i == 0 else ' (again)'}: {reply}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--tools", choices=list(TOOL_BEHAVIOURS), default=None, help="default: both")
    parser.add_argument("--runs", type=int, default=1, help="runs per behaviour; prints a summary")
    parser.add_argument("--quiet", action="store_true", help="summary only, no transcripts")
    args = parser.parse_args()
    summary = []
    for behaviour in [args.tools] if args.tools else ["non_blocking", "blocking"]:
        for _ in range(args.runs):
            turns = asyncio.run(probe(behaviour, LINES))
            if not args.quiet:
                show(behaviour, turns)
            audio = sorted(t["first_audio_s"] for t in turns if t["first_audio_s"] is not None)
            summary.append((behaviour, audible_duplicates(turns), audio[len(audio) // 2] if audio else None,
                            sum(1 for t in turns for x in t["tools"] if "-> Refused" in x)))
    print("\n--- summary (behaviour, audible duplicates, median first audio s, refused tool calls)")
    for row in summary:
        print(row)


if __name__ == "__main__":
    main()
