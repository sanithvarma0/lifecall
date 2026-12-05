"""One request end to end through the ADK agent (S3): intake -> agent -> calls -> summary.

    python -m scripts.run_request --text "O negative 2 units PRBC kavali, Gachibowli daggara"
    python -m scripts.run_request --audio request.wav
    python -m scripts.run_request --text "..." --real 0 --simulated 2      # no phone rings

Real calls ring the builder's test phone (test mode). Runs on the VM next to the workers.
Prints each agent step, each call's progress, and the agent's final summary.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path

from agent.coordinator import run_request
from agent.tools import Run
from backend import store
from backend.intake import locate, parse
from backend.settings import get_settings
from backend.sources.places import Places


def say(kind: str, payload: dict) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    details = ", ".join(f"{k}={v}" for k, v in payload.items() if v not in (None, ""))
    print(f"{stamp}  {kind:16} {details}", flush=True)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    settings = get_settings()
    batch = settings.raw["batch"]
    parser = argparse.ArgumentParser()
    parser.add_argument("--text")
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--language", default=settings.voice.default_language, choices=["te", "hi", "en"],
                        help="The language the calls start in (the coordinator's choice; default Telugu)")
    parser.add_argument("--real", type=int, default=batch["real_calls"])
    parser.add_argument("--simulated", type=int, default=batch["simulated_calls"])
    args = parser.parse_args()

    if args.audio:
        intake = parse(audio=args.audio.read_bytes(), mime_type="audio/" + args.audio.suffix.lstrip("."))
    else:
        intake = parse(text=args.text)
    intake = locate(intake, Places(settings.secrets.google_maps_api_key))
    say("intake", {"heard": intake.transcript, "group": intake.group, "component": intake.component,
                   "units": intake.units, "area": intake.place_name or intake.area_text,
                   "missing": ", ".join(intake.missing)})
    if not intake.complete:
        sys.exit(f"The request is missing: {', '.join(intake.missing)}. The console would ask for these.")

    need = {"group": intake.group, "component": intake.component, "units": intake.units}
    request_id = store.create_request({"need": need, "area_text": intake.area_text, "lat": intake.lat,
                                       "lng": intake.lng, "urgency": intake.urgency, "start_language": args.language,
                                       "transcript": intake.transcript, "status": "confirmed"})
    run = Run(request_id, need, intake.lat, intake.lng, args.language, say, real=args.real,
              simulated=args.simulated)
    text = (f"Request {request_id} is confirmed: {intake.units} units of {intake.group} {intake.component}, "
            f"urgency {intake.urgency}, near {intake.place_name or intake.area_text}. Find it.")
    summary = asyncio.run(run_request(run, text, settings))
    print("\n--- agent summary\n" + summary)


if __name__ == "__main__":
    main()
