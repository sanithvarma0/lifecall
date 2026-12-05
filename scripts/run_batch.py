"""One request end to end, without the agent or the console (S2.5): find, rank and call.

    python -m scripts.run_batch --group O- --component PRBC --units 2 --area Gachibowli
    python -m scripts.run_batch --area Gachibowli --real 1 --simulated 1      # development default
    python -m scripts.run_batch --area Gachibowli --real 1 --simulated 0      # demo: real calls only

Real calls ring the builder's test phone (test mode; can_dial). Runs on the VM next to the
caller and facility workers. Writes the request and its calls to Firestore and prints the
ranked, verified results.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timedelta, timezone

from livekit import api

from backend import store
from backend.batch import BatchState, run_batch
from backend.facilities import build_batch, find, history, rank, stock_hints
from backend.settings import get_settings
from backend.sources.eraktkosh import COMPONENT_CODES, GROUP_CODES, ERaktKosh
from backend.sources.places import Places


def say(kind: str, payload: dict) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    details = ", ".join(f"{k}={v}" for k, v in payload.items() if v not in (None, ""))
    print(f"{stamp}  {kind:22} {details}", flush=True)


def own_history(group: str, component: str, settings) -> tuple[dict, dict]:
    """Our latest verified answers for this need from recent calls (real calls only; facilities.history)."""
    since = datetime.now(timezone.utc) - timedelta(minutes=settings.raw["ranking"]["fresh_confirm_min"])
    query = store.db().collection(store.CALLS).where(filter=store._where("created_at", ">=", since))
    return history((doc.to_dict() for doc in query.stream()), group, component)


async def main_async(args) -> None:
    settings = get_settings()
    places = Places(settings.secrets.google_maps_api_key)
    spot = places.search(f"{args.area}, Hyderabad")
    if not spot:
        sys.exit(f"Could not find {args.area!r} on Google Places")
    lat, lng = spot[0]["location"]["latitude"], spot[0]["location"]["longitude"]
    need = {"group": args.group, "component": args.component, "units": args.units}
    request_id = store.create_request({"need": need, "area_text": args.area, "lat": lat, "lng": lng,
                                       "start_language": args.language, "status": "searching",
                                       "radius_km": args.radius})
    say("request", {"id": request_id, "need": f"{args.group} {args.component} x{args.units}", "area": args.area,
                    "at": f"{lat:.4f},{lng:.4f}"})

    found = find(store.list_facilities(), lat, lng, args.radius)
    say("found", {"centres": len(found), "within_km": args.radius})
    hints = stock_hints(found, args.group, args.component, ERaktKosh(), settings) if found else {}
    confirmed, said_no = own_history(args.group, args.component, settings)
    ranked = rank(found, hints, confirmed_at=confirmed, said_no_at=said_no, settings=settings)
    by_id = {f["id"]: f for f in found}
    for i, r in enumerate(ranked[:6], 1):
        say("ranked", {"#": i, "centre": by_id[r.facility_id]["name"][:48], "score": r.score,
                       "why": "; ".join(r.reasons)})
    batch = build_batch(ranked, by_id, args.real + args.simulated, places)
    store.update_request(request_id, {"status": "calling", "ranked": [
        {"facility_id": r.facility_id, "score": r.score, "reasons": r.reasons} for r in ranked[:10]]})

    s = settings.secrets
    lk = api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret)
    try:
        state = BatchState(request_id, need, args.language, settings, lk, say)
        calls = await run_batch(state, batch, real=args.real, simulated=args.simulated, hints=hints,
                                demo_script=True)
    finally:
        await lk.aclose()

    print("\n--- results (verified)")
    for c in calls:
        label = "answered by builder (test mode)" if c["mode"] == "real" else f"simulated: {c.get('behaviour')}"
        print(f"{c['facility_name'][:50]:50} [{label}]  {c['status']}: {c.get('summary', '')}")
    status = "results_ready" if state.confirmed else "no_result"
    store.update_request(request_id, {"status": status, "confirmed": state.confirmed})
    print(f"\n{state.confirmed} confirmed. Request {request_id}: {status}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    settings = get_settings()
    batch = settings.raw["batch"]
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", default="O-", choices=list(GROUP_CODES))
    parser.add_argument("--component", default="PRBC", choices=list(COMPONENT_CODES))
    parser.add_argument("--units", type=int, default=2)
    parser.add_argument("--area", default="Gachibowli")
    parser.add_argument("--language", default=settings.voice.default_language, choices=["te", "hi", "en"])
    parser.add_argument("--radius", type=float, default=batch["radius_steps_km"][0])
    parser.add_argument("--real", type=int, default=batch["real_calls"])
    parser.add_argument("--simulated", type=int, default=batch["simulated_calls"])
    asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    main()
