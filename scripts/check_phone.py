"""Read-only checks before a real call: trunk ID, Twilio account type, India permissions.

    uv run python -m scripts.check_phone

Prints only yes/no answers and public numbers, never keys.
"""

from __future__ import annotations

import asyncio
import os
import sys

import httpx
from dotenv import load_dotenv
from livekit import api

from backend.settings import ROOT


async def trunk_matches() -> bool:
    lk = api.LiveKitAPI(os.environ["LIVEKIT_URL"], os.environ["LIVEKIT_API_KEY"], os.environ["LIVEKIT_API_SECRET"])
    try:
        trunks = (await lk.sip.list_outbound_trunk(api.ListSIPOutboundTrunkRequest())).items
        return any(t.sip_trunk_id == os.environ.get("LIVEKIT_SIP_OUTBOUND_TRUNK_ID") for t in trunks)
    finally:
        await lk.aclose()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(ROOT / ".env")
    print(f"outbound trunk ID in .env matches LiveKit: {asyncio.run(trunk_matches())}")
    sid, token = os.environ["TWILIO_ACCOUNT_SID"], os.environ["TWILIO_AUTH_TOKEN"]
    with httpx.Client(auth=(sid, token), timeout=20) as http:
        account = http.get(f"https://api.twilio.com/2010-04-01/Accounts/{sid}.json").json()
        print(f"Twilio account type: {account.get('type')}, status: {account.get('status')}")
        india = http.get("https://voice.twilio.com/v1/DialingPermissions/Countries/IN")
        if india.status_code == 200:
            data = india.json()
            print(f"Voice to India: low-risk numbers enabled = {data.get('low_risk_numbers_enabled')}, "
                  f"high-risk special = {data.get('high_risk_special_numbers_enabled')}")
        else:
            print(f"Voice dialing permissions: could not read (HTTP {india.status_code})")
        demo = os.environ.get("DEMO_ROUTE_PHONE", "")
        verified = http.get(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/OutgoingCallerIds.json",
                            params={"PhoneNumber": demo}).json().get("outgoing_caller_ids", [])
        print(f"Demo phone is a verified caller ID (needed on a trial account): {bool(verified)}")


if __name__ == "__main__":
    main()
