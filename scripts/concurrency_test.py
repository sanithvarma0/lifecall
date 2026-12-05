"""How many calls can run at once (build/BUILD_PLAN.md S2.6). Starts N simulated calls at the
same moment and reports, for each, whether the caller joined, whether the simulated blood bank
joined, the outcome and the turn latency. No phone is involved.

    python -m scripts.concurrency_test 2
    python -m scripts.concurrency_test 3 --behaviour as_portal

A simulated call uses two agent sessions (caller + simulated blood bank); LiveKit's free Build
plan allows 5 concurrent agent sessions, which this measures in practice for self-hosted workers.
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
from backend.persona import build_persona
from backend.settings import ROOT, get_settings

CALL_LOG_DIR = ROOT / "data" / "calls"
NEED = {"group": "O negative", "component": "packed red blood cells", "units": "2"}


async def start_one(settings, index: int, behaviour: str, language: str) -> dict:
    call_id = time.strftime("%m%d-%H%M%S-") + f"c{index}" + uuid.uuid4().hex[:3]
    facility = f"Test Blood Centre {index + 1}"
    persona = build_persona(facility, NEED, behaviour, language)
    meta = {"call_id": call_id, "kind": "blood_bank_availability", "language": language,
            "facility": {"name": facility}, "simulated": True, "behaviour": behaviour, "need": NEED}
    s = settings.secrets
    lk = api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret)
    started = time.monotonic()
    try:
        room = await open_call(lk, settings, meta)
        caller_s = round(time.monotonic() - started, 1)
        await dispatch_facility(lk, settings, room, call_id, persona)
        return {"call_id": call_id, "caller_joined_s": caller_s, "error": None}
    except Exception as exc:  # noqa: BLE001  (one failing call must not stop the others)
        return {"call_id": call_id, "caller_joined_s": None, "error": f"{type(exc).__name__}: {exc}"}
    finally:
        await lk.aclose()


def summarise(path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    events = [e["event"] for e in data.get("events", [])]
    turns = [t["stopped_to_voice_s"] for t in data.get("turns", [])]
    result = data.get("result") or {}
    return {"facility_joined": "joined" in events and "nobody_joined" not in events,
            "lines": len(data.get("lines", [])), "outcome": result.get("outcome"),
            "facts": len(result.get("facts", [])),
            "median_turn_s": sorted(turns)[len(turns) // 2] if turns else None,
            "end": result.get("end_reason")}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("n", type=int)
    parser.add_argument("--behaviour", default="as_portal")
    parser.add_argument("--language", default="te")
    parser.add_argument("--wait", type=int, default=300)
    args = parser.parse_args()
    settings = get_settings()

    async def start_all() -> list[dict]:
        return await asyncio.gather(*(start_one(settings, i, args.behaviour, args.language)
                                      for i in range(args.n)))

    t0 = time.monotonic()
    starts = asyncio.run(start_all())
    print(f"Started {args.n} calls in {time.monotonic() - t0:.1f} s", flush=True)
    for s in starts:
        print(f"  {s['call_id']}: caller joined in {s['caller_joined_s']} s" if not s["error"]
              else f"  {s['call_id']}: FAILED to start: {s['error']}", flush=True)

    pending = {s["call_id"] for s in starts if not s["error"]}
    deadline = time.monotonic() + args.wait
    while pending and time.monotonic() < deadline:
        pending = {c for c in pending if not (CALL_LOG_DIR / f"{c}.json").exists()}
        time.sleep(2)
    time.sleep(1)

    print("\n--- results")
    ok = 0
    for s in starts:
        if s["error"]:
            print(f"{s['call_id']}: did not start")
            continue
        path = CALL_LOG_DIR / f"{s['call_id']}.json"
        if not path.exists():
            print(f"{s['call_id']}: no call log after {args.wait} s")
            continue
        r = summarise(path)
        good = r["facility_joined"] and r["outcome"] and r["lines"] >= 4
        ok += bool(good)
        print(f"{s['call_id']}: {'OK ' if good else 'BAD'} blood bank joined={r['facility_joined']} "
              f"lines={r['lines']} outcome={r['outcome']} facts={r['facts']} "
              f"median turn={r['median_turn_s']} s  end={r['end']}")
    print(f"\n{ok} of {args.n} calls completed normally ({2 * args.n} agent sessions at once)")


if __name__ == "__main__":
    main()
