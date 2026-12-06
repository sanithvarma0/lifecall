"""Probe the voice intake's language: Gemini Live with the intake's instructions and tools, the
person's lines typed in (Telugu after an English greeting, as in the builder's test on 6 Dec), and
the language of every reply LifeCall gives. Tool results are the real ones from IntakeState.

    uv run python -m evals.intake_probe            # 3 runs
    uv run python -m evals.intake_probe --runs 1
    uv run python -m evals.intake_probe --mixed     # answers with English numbers and blood names

Reports each reply with its script (te, hi, or en when there is no Indian script) and, per run,
whether any reply after the person's first Telugu line fell back to English.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from typing import Any

from google import genai
from google.genai import types

from backend.settings import get_settings
from backend.sources.eraktkosh import COMPONENT_CODES, GROUP_CODES
from voice.engine.speech_text import indian_script
from voice.intake import OPENING_CUE, IntakeState, instructions
from voice.worker import TOOL_BEHAVIOURS, live_voice
from backend.models import Language

LINES = [
    "తెలుగులో మాట్లాడగలరా? నాకు AB పాజిటివ్ బ్లడ్ కావాలి.",
    "మూడు యూనిట్లు. డాక్టర్ ప్యాక్డ్ రెడ్ సెల్స్ అని రాశారు.",
    "అవును, సరిగ్గా ఉంది. థాంక్యూ.",
]
# Code-mixed, as Telugu speakers often answer: numbers and the blood's name in English words.
MIXED = [
    "తెలుగులో మాట్లాడగలరా? నాకు AB పాజిటివ్ బ్లడ్ కావాలి.",
    "3 units, PRBC.",
    "Avunu, correct. Thank you.",
]
QUIET_S = 5.0


def declarations() -> list[types.FunctionDeclaration]:
    text = types.Schema(type=types.Type.STRING)
    return [
        types.FunctionDeclaration(
            name="update_request",
            description="Save what the person said about their request. Call it every time they state or "
                        "correct any detail, with only the details they just gave.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={
                "group": types.Schema(type=types.Type.STRING, enum=list(GROUP_CODES)),
                "component": types.Schema(type=types.Type.STRING, enum=list(COMPONENT_CODES)),
                "units": types.Schema(type=types.Type.INTEGER),
                "urgency": types.Schema(type=types.Type.STRING, enum=["now", "today"]),
                "area": text,
            }),
            behavior=TOOL_BEHAVIOURS["blocking"]),
        types.FunctionDeclaration(name="end_conversation", description="End the conversation, after your short goodbye.",
                                  behavior=TOOL_BEHAVIOURS["blocking"]),
    ]


def script(text: str) -> str:
    return indian_script(text) or "en"


async def run_once(lines: list[str]) -> list[dict[str, Any]]:
    settings = get_settings()
    state = IntakeState(area_known=True)
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=instructions("Gachibowli"),
        tools=[types.Tool(function_declarations=declarations())],
        output_audio_transcription=types.AudioTranscriptionConfig(),
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=live_voice(settings, Language.ENGLISH)))),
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
            for line in [None, *lines]:
                if line is not None and hasattr(state, "person_said"):
                    state.person_said(line)
                text = line if line is not None else f"[{OPENING_CUE}]"
                await session.send_client_content(
                    turns=types.Content(role="user", parts=[types.Part(text=text)]), turn_complete=True)
                turn: dict[str, Any] = {"line": line, "replies": [], "tools": []}
                current: list[str] = []
                while True:
                    try:
                        _, message = await asyncio.wait_for(queue.get(), timeout=QUIET_S)
                    except TimeoutError:
                        break
                    content = message.server_content
                    if content and content.output_transcription and content.output_transcription.text:
                        current.append(content.output_transcription.text)
                    if content and content.turn_complete and "".join(current).strip():
                        turn["replies"].append("".join(current).strip())
                        current = []
                    if message.tool_call:
                        responses = []
                        for call in message.tool_call.function_calls or []:
                            args = dict(call.args or {})
                            result = (json.dumps(state.update(**args)) if call.name == "update_request"
                                      else "Ending after your goodbye.")
                            turn["tools"].append(f"{call.name} {args}")
                            responses.append(types.FunctionResponse(id=call.id, name=call.name,
                                                                    response={"output": result}))
                        await session.send_tool_response(function_responses=responses)
                if "".join(current).strip():
                    turn["replies"].append("".join(current).strip())
                turns.append(turn)
        finally:
            reader.cancel()
    return turns


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--mixed", action="store_true", help="code-mixed answers after the first Telugu line")
    args = parser.parse_args()
    runs, lines = args.runs, MIXED if args.mixed else LINES
    drifted = 0
    for n in range(1, runs + 1):
        turns = asyncio.run(run_once(lines))
        print(f"\n=== run {n}")
        fell_back = False
        for i, turn in enumerate(turns):
            print(f"> {turn['line'] or '(opening)'}")
            for tool in turn["tools"]:
                print(f"    tool: {tool}")
            for reply in turn["replies"]:
                print(f"  [{script(reply)}] {reply}")
                if i >= 1 and script(reply) == "en":
                    fell_back = True
        drifted += fell_back
        print(f"--- run {n}: {'FELL BACK TO ENGLISH' if fell_back else 'stayed in Telugu'}")
    print(f"\n{drifted}/{runs} runs fell back to English after the person spoke Telugu")


if __name__ == "__main__":
    main()
