"""How long the ADK agent takes between its steps, without placing any call (S7 latency).

Runs the coordinator on a real request with a batch of 0 calls, so only the agent's thinking
and the tools' own work are timed. Prints the gap before each tool call for each run.

    uv run python -m evals.agent_speed 3
    uv run python -m evals.agent_speed 3 --level MEDIUM
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
import time

from agent.coordinator import run_request
from agent.tools import Run
from backend import store
from backend.settings import get_settings

NEED = {"group": "O-", "component": "PRBC", "units": 2}
GACHIBOWLI = (17.4400802, 78.3489168)


async def one(settings) -> list[tuple[str, float]]:
    marks: list[tuple[str, float]] = []
    started = time.perf_counter()
    last = [started]

    def on_event(kind: str, payload: dict) -> None:
        now = time.perf_counter()
        if kind == "agent.step" and payload.get("status") == "started":
            marks.append((payload["tool"], now - last[0]))
        if kind == "agent.step" and payload.get("status") == "done":
            last[0] = now
        if kind == "agent.summary":
            marks.append(("summary", now - last[0]))

    request_id = store.create_request({"need": NEED, "area_text": "Gachibowli", "lat": GACHIBOWLI[0],
                                       "lng": GACHIBOWLI[1], "status": "confirmed", "note": "agent_speed probe"})
    run = Run(request_id, NEED, *GACHIBOWLI, "te", on_event, real=0, simulated=0)
    await run_request(run, f"Request {request_id} is confirmed: 2 units of O- PRBC, urgency now, near Gachibowli. "
                           "Find it.", settings)
    marks.append(("total", time.perf_counter() - started))
    return marks


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", type=int, nargs="?", default=3)
    parser.add_argument("--level", default=None, help="orchestrator thinking level (default: config.yaml)")
    args = parser.parse_args()
    settings = get_settings()
    if args.level:
        settings.raw.setdefault("orchestrator", {})["thinking_level"] = args.level
    gaps: dict[str, list[float]] = {}
    for i in range(args.runs):
        marks = asyncio.run(one(settings))
        print(f"run {i + 1}: " + ", ".join(f"{name} +{gap:.1f}s" for name, gap in marks), flush=True)
        for name, gap in marks:
            gaps.setdefault(name, []).append(gap)
    print("\nmedian thinking before each step: " + ", ".join(
        f"{name} {statistics.median(v):.1f}s (max {max(v):.1f})" for name, v in gaps.items()))


if __name__ == "__main__":
    main()
