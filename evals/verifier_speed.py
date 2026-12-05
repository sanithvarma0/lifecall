"""How fast, and how right, the verifier is with each model and thinking level, on saved call
logs (S7 latency). The code checks decide what is confirmed, so a faster model can at worst
confirm fewer facts; this measures how many fewer, and how much time it saves.

    uv run python -m evals.verifier_speed                 # every log in data/calls/

Compares each set-up with the current one (Flash, MEDIUM) per call: outcome and confirmed facts.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from backend.settings import ROOT, get_settings
from backend.verifier import verify_call

SETUPS = [("flash MEDIUM", "writer", "MEDIUM"), ("flash LOW", "writer", "LOW"), ("lite LOW", "lite", "LOW")]


def run(log: dict, model: str, level: str) -> tuple[float, str, set[str]]:
    started = time.perf_counter()
    result = verify_call(log, model=model, thinking_level=level)
    confirmed = {f"{f.name}={f.value}" for f in result.facts if f.confirmed}
    return time.perf_counter() - started, result.outcome.value, confirmed


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    settings = get_settings()
    models = {"writer": settings.models.writer, "lite": settings.models.lite}
    logs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "data" / "calls").glob("*.json"))]
    logs = [log for log in logs if any(line.get("speaker") == "other" for line in log.get("lines", []))]
    if len(sys.argv) > 1:
        logs = logs[-int(sys.argv[1]):]  # the most recent N
    results: dict[str, list[tuple[float, str, set[str]]]] = {}
    for name, model_key, level in SETUPS:
        with ThreadPoolExecutor(max_workers=4) as pool:
            results[name] = list(pool.map(lambda log: run(log, models[model_key], level), logs))
    base = results[SETUPS[0][0]]
    print(f"{len(logs)} call logs with the other side speaking\n")
    for name, rows in results.items():
        times = [r[0] for r in rows]
        same_outcome = sum(r[1] == b[1] for r, b in zip(rows, base))
        fewer = sum(len(b[2] - r[2]) for r, b in zip(rows, base))
        more = sum(len(r[2] - b[2]) for r, b in zip(rows, base))
        print(f"{name:13} median {statistics.median(times):5.1f} s  max {max(times):5.1f} s  "
              f"same outcome {same_outcome}/{len(rows)}  facts missed vs base {fewer}, extra {more}")
    print("\nDifferences from the base, per call:")
    for i, log in enumerate(logs):
        for name, rows in list(results.items())[1:]:
            r, b = rows[i], base[i]
            if r[1] != b[1] or r[2] != b[2]:
                print(f"  {log.get('call_id')} {name}: outcome {b[1]} -> {r[1]}; missed {sorted(b[2] - r[2])}; "
                      f"extra {sorted(r[2] - b[2])}")


if __name__ == "__main__":
    main()
