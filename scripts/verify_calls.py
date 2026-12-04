"""Run the verifier on saved call logs and print a short report per call.

    uv run python -m scripts.verify_calls                 # every log in data/calls/
    uv run python -m scripts.verify_calls data/calls/1204-125827-7112.json

Calls Gemini (the writer model) once per call that someone answered.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from backend.settings import ROOT
from backend.verifier import verify_call


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    paths = [Path(p) for p in sys.argv[1:]] or sorted((ROOT / "data" / "calls").glob("*.json"))
    for path in paths:
        log = json.loads(path.read_text(encoding="utf-8"))
        live = (log.get("result") or {}).get("outcome")
        result = verify_call(log)
        print(f"\n=== {result.call_id} ({result.language.value})  live: {live}  ->  model: "
              f"{result.model_outcome.value}  ->  verified: {result.outcome.value}")
        for fact in result.facts:
            mark = "OK " if fact.confirmed else "NOT"
            why = "" if fact.confirmed else f"   <- {fact.reason}"
            print(f"  {mark} {fact.name} = {fact.value}  [line {fact.line_no}] \"{fact.quote}\"{why}")
        print(f"  summary: {result.summary_en}")


if __name__ == "__main__":
    main()
