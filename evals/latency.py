"""Measure one conversation turn's latency per model and thinking level.

    uv run python -m evals.latency
"""

from __future__ import annotations

import sys
import time

from backend.llm import Gemini
from backend.models import Language
from backend.settings import get_settings
from voice.engine.state import ConversationState
from voice.engine.tools import tool_specs
from voice.text_mode import availability_record


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    settings = get_settings()
    gemini = Gemini(settings)
    record = availability_record(settings, Language.TELUGU, group="O negative", component="packed red blood cells",
                                 units="2")
    from voice.engine.prompt import build_instructions
    instructions = build_instructions(record, "female")
    tools = tool_specs(ConversationState(record))
    state = ConversationState(record)
    messages = [{"role": "system", "content": instructions},
                {"role": "user", "content": "హలో, బ్లడ్ బ్యాంక్. "
                                            "O negative undi, cheppandi"},
                {"role": "system", "content": state.status()}]
    print(f"instructions: {len(instructions)} chars, tools: {len(tools)}")
    for model in (settings.models.conversation, settings.models.lite):
        for level in ("LOW", "MEDIUM"):
            first = None
            t0 = time.perf_counter()

            def on_text(_: str) -> None:
                nonlocal first
                if first is None:
                    first = time.perf_counter() - t0
            try:
                result = gemini.stream_turn(model=model, messages=messages, tools=tools, on_text=on_text,
                                            thinking_level=level)
                total = time.perf_counter() - t0
                calls = [c.name for c in result.tool_calls or []]
                print(f"{model:24} {level:6} first text {first if first is None else round(first, 2)} s, "
                      f"total {total:.2f} s, thoughts {result.usage.get('thoughts_token_count')}, "
                      f"prompt {result.usage.get('prompt_token_count')}, tools {calls}, text {result.content!r:.80}")
            except Exception as error:  # noqa: BLE001
                print(f"{model:24} {level:6} ERROR {str(error)[:160]}")


if __name__ == "__main__":
    main()
