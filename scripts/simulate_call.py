"""One simulated call end to end: LifeCall's caller agent against a simulated blood bank
(Gemini Live persona). No phone is involved. Needs both workers running
(`voice.worker` and `voice.facility_worker`), as on the VM.

    python -m scripts.simulate_call --behaviour as_portal
    python -m scripts.simulate_call --behaviour none_today --language hi

Prints the caller's transcript, tools, latency and result (the persona's own words are only
in the caller's transcript, as the other side), then the verified outcome.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import uuid

from livekit import api

from backend.calls import dispatch_facility, open_call
from backend.persona import behaviour_names, build_persona
from backend.settings import ROOT, get_settings
from backend.verifier import verify_call
from scripts.call_me import print_log

CALL_LOG_DIR = ROOT / "data" / "calls"


async def start(settings, meta, persona) -> None:
    s = settings.secrets
    lk = api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret)
    try:
        room = await open_call(lk, settings, meta)
        sent = await dispatch_facility(lk, settings, room, meta["call_id"], persona)
        print(f"Caller in {room}; simulated blood bank "
              f"{'dispatched' if sent else 'not dispatched (no_answer)'}: {persona.staff_name}, {persona.behaviour}",
              flush=True)
    finally:
        await lk.aclose()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    settings = get_settings()
    parser = argparse.ArgumentParser()
    parser.add_argument("--behaviour", default="as_portal", choices=behaviour_names())
    parser.add_argument("--language", default="te", choices=["te", "hi", "en"])
    parser.add_argument("--facility", default="Omega Hospital Blood Centre")
    parser.add_argument("--wait", type=int, default=300)
    args = parser.parse_args()

    need = {"group": "O negative", "component": "packed red blood cells", "units": "2"}
    call_id = time.strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    persona = build_persona(args.facility, need, args.behaviour, args.language)
    meta = {"call_id": call_id, "kind": "blood_bank_availability", "language": args.language,
            "facility": {"name": args.facility}, "simulated": True, "behaviour": args.behaviour, "need": need}
    asyncio.run(start(settings, meta, persona))
    path = CALL_LOG_DIR / f"{call_id}.json"
    deadline = time.monotonic() + args.wait
    while time.monotonic() < deadline and not path.exists():
        time.sleep(2)
    if not path.exists():
        print("No call log yet; check both workers' output.")
        return
    time.sleep(1)
    print_log(path)
    result = verify_call(json.loads(path.read_text(encoding="utf-8")))
    print(f"\n--- verified (simulated): {result.summary_en}")


if __name__ == "__main__":
    main()
