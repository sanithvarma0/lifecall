"""Development only: ring the builder's own phone with one LifeCall call, and print the log.

Test mode only. The call can go to DEMO_ROUTE_PHONE and nowhere else, and that number
must also be in ALLOWED_NUMBERS (the full `can_dial` guard arrives with the back end).
Needs the caller worker running: `uv run python -m voice.worker dev`.

    uv run python -m scripts.call_me --language te
    uv run python -m scripts.call_me --language hi --group "B positive" --units 1

The dial order is AgentHire's: open the room, dispatch the agent, wait until it has
joined, and only then ring the phone (otherwise the phone is answered into silence).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import uuid

from livekit import api

from backend.settings import ROOT, Settings, get_settings

AGENT_JOIN_SECONDS = 20
CALL_LOG_DIR = ROOT / "data" / "calls"


def dial_target(settings: Settings) -> str:
    """Test mode routes every call to the builder's phone; refuse anything else."""
    if not settings.test_mode:
        sys.exit("Refused: this script runs only in test mode.")
    target = settings.demo_route_phone
    if not target or target not in settings.allowed_numbers:
        sys.exit("Refused: DEMO_ROUTE_PHONE must be set and listed in ALLOWED_NUMBERS.")
    return target


async def agent_joined(lk: api.LiveKitAPI, room: str) -> bool:
    deadline = time.monotonic() + AGENT_JOIN_SECONDS
    while time.monotonic() < deadline:
        found = await lk.room.list_participants(api.ListParticipantsRequest(room=room))
        if any(p.kind == api.ParticipantInfo.AGENT for p in found.participants):
            return True
        await asyncio.sleep(0.5)
    return False


async def place_call(settings: Settings, to: str, meta: dict) -> None:
    s = settings.secrets
    room = f"call-{meta['call_id']}"
    lk = api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret)
    try:
        await lk.room.create_room(api.CreateRoomRequest(name=room, empty_timeout=60))
        await lk.agent_dispatch.create_dispatch(api.CreateAgentDispatchRequest(
            agent_name=settings.agent_name, room=room, metadata=json.dumps(meta)))
        if not await agent_joined(lk, room):
            await lk.room.delete_room(api.DeleteRoomRequest(room=room))
            sys.exit(f"No agent named {settings.agent_name!r} joined within {AGENT_JOIN_SECONDS} s. "
                     f"Is `uv run python -m voice.worker dev` running?")
        print(f"Agent in the room; ringing {to[:-4]}****", flush=True)
        await lk.sip.create_sip_participant(api.CreateSIPParticipantRequest(
            sip_trunk_id=s.livekit_sip_outbound_trunk_id, sip_call_to=to, room_name=room,
            participant_identity="phone", participant_name="Blood bank (test: builder)",
            wait_until_answered=False, play_dialtone=False))
    finally:
        await lk.aclose()


def print_log(path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    print("\n--- transcript")
    for line in data["lines"]:
        print(f"{line['t']:6.1f}s  {line['speaker']:5}  {line['text']}")
    print("\n--- tools")
    for tool in data["tools"]:
        print(f"{tool['t']:6.1f}s  {tool['name']} {json.dumps(tool['arguments'], ensure_ascii=False)} -> {tool['result']}")
    turns = [t["stopped_to_voice_s"] for t in data["turns"]]
    if turns:
        print(f"\n--- turn latency (other side stops -> agent voice): {turns}  median {sorted(turns)[len(turns) // 2]} s")
    print(f"\nnoise cancellation: {data.get('noise_cancellation', 'not logged')}")
    print("\n--- result")
    print(json.dumps(data.get("result"), ensure_ascii=False, indent=2))
    print(f"\nlog: {path}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    settings = get_settings()
    parser = argparse.ArgumentParser()
    parser.add_argument("--language", default="te", choices=["te", "hi", "en"])
    parser.add_argument("--group", default="O negative")
    parser.add_argument("--component", default="packed red blood cells")
    parser.add_argument("--units", default="2")
    parser.add_argument("--facility", default="Omega Hospital Blood Centre",
                        help="The blood bank the call is to (you answer as them)")
    parser.add_argument("--voice", default=None, help="A Gemini Live voice for this call, e.g. Sulafat, Achird")
    parser.add_argument("--gender", default=None, choices=["female", "male"],
                        help="The --voice's gender, for gendered word forms (required with --voice)")
    parser.add_argument("--noise", default=None, choices=["telephony", "none"],
                        help="Noise filter for this call (default: config.yaml voice.noise_cancellation)")
    parser.add_argument("--tools", default=None, choices=["blocking", "non_blocking"],
                        help="Gemini Live tool behaviour for this call (default: config.yaml)")
    parser.add_argument("--wait", type=int, default=300, help="Seconds to wait for the call log")
    args = parser.parse_args()

    if args.voice and not args.gender:
        parser.error("--voice needs --gender (female or male)")
    to = dial_target(settings)
    call_id = time.strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    meta = {"call_id": call_id, "kind": "blood_bank_availability", "language": args.language,
            "facility": {"name": args.facility}, "simulated": False,
            "need": {"group": args.group, "component": args.component, "units": args.units}}
    if args.voice:
        meta["voice"], meta["gender"] = args.voice, args.gender
    if args.noise:
        meta["noise_cancellation"] = args.noise
    if args.tools:
        meta["tool_behaviour"] = args.tools
    asyncio.run(place_call(settings, to, meta))
    path = CALL_LOG_DIR / f"{call_id}.json"
    print(f"Call {call_id} placed. Answer your phone and play the blood bank. Waiting for the call to end...",
          flush=True)
    deadline = time.monotonic() + args.wait
    while time.monotonic() < deadline and not path.exists():
        time.sleep(2)
    if path.exists():
        time.sleep(1)
        print_log(path)
    else:
        print("No call log yet; check the worker's output.")


if __name__ == "__main__":
    main()
