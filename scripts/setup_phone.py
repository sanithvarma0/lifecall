"""One-time setup of real phone calls: Twilio number and SIP trunk, connected to LiveKit.

    ./.venv/Scripts/python.exe scripts/setup_phone.py            # create what is missing
    ./.venv/Scripts/python.exe scripts/setup_phone.py --check    # show what exists, change nothing

Needs in .env: TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, LIVEKIT_SIP_URI, and the LiveKit keys.
Safe to run again: it reuses the number, trunk and LiveKit objects it created before, and
writes the resulting IDs back into .env (TWILIO_PHONE_NUMBER, LIVEKIT_SIP_OUTBOUND_TRUNK_ID, ...).
Buying the number costs about $1.15 a month on the Twilio account.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import re
import secrets
import string
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv
from livekit import api

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
load_dotenv(ENV)

# Copied from SevaMitra (see README). The name is kept on purpose: it is how this script
# finds the Twilio trunk and LiveKit trunks created earlier, so `--check` reuses them
# instead of buying a new number. LifeCall's dispatch uses AGENT_NAME from .env.
NAME = "sevamitra"
TWILIO = "https://api.twilio.com/2010-04-01"
TRUNKING = "https://trunking.twilio.com/v1"


def need(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        sys.exit(f"Missing {name} in .env")
    return value


def save_env(key: str, value: str) -> None:
    """Set KEY=value in .env, replacing an existing line."""
    text = ENV.read_text(encoding="utf-8")
    line = f"{key}={value}"
    if re.search(rf"^{key}=.*$", text, flags=re.M):
        text = re.sub(rf"^{key}=.*$", line, text, flags=re.M)
    else:
        text = text.rstrip("\n") + f"\n{line}\n"
    ENV.write_text(text, encoding="utf-8")
    os.environ[key] = value


def strong_password() -> str:
    """Twilio requires 12+ characters with upper and lower case letters and a digit."""
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(24))
        if any(c.isupper() for c in pw) and any(c.islower() for c in pw) and any(c.isdigit() for c in pw):
            return pw


def edge_address(domain: str) -> str:
    """Twilio's localized termination URI. The plain <name>.pstn.twilio.com goes to the Ashburn (US) edge, so
    a call to an Indian mobile crossed the world twice and the audio broke up. Singapore is the edge nearest
    India; set TWILIO_EDGE= (empty) for the default."""
    edge = os.getenv("TWILIO_EDGE", "singapore").strip()
    return domain.replace(".pstn.twilio.com", f".pstn.{edge}.twilio.com") if edge else domain


class Twilio:
    def __init__(self, sid: str, token: str):
        self.sid = sid
        self.http = httpx.Client(auth=(sid, token), timeout=30)

    def get(self, url: str, **params) -> dict:
        r = self.http.get(url, params=params)
        r.raise_for_status()
        return r.json()

    def post(self, url: str, **data) -> dict:
        r = self.http.post(url, data=data)
        if r.status_code >= 400:
            sys.exit(f"Twilio error {r.status_code} on {url}: {r.text[:400]}")
        return r.json()

    # number
    def phone_number(self, check: bool) -> tuple[str, str] | None:
        existing = self.get(f"{TWILIO}/Accounts/{self.sid}/IncomingPhoneNumbers.json", PageSize=50)
        for n in existing.get("incoming_phone_numbers", []):
            if n.get("capabilities", {}).get("voice"):
                return n["sid"], n["phone_number"]
        if check:
            return None
        found = self.get(f"{TWILIO}/Accounts/{self.sid}/AvailablePhoneNumbers/US/Local.json",
                         VoiceEnabled="true", PageSize=1)
        choices = found.get("available_phone_numbers", [])
        if not choices:
            sys.exit("Twilio offered no US local voice numbers")
        bought = self.post(f"{TWILIO}/Accounts/{self.sid}/IncomingPhoneNumbers.json",
                           PhoneNumber=choices[0]["phone_number"], FriendlyName=NAME)
        print(f"Bought {bought['phone_number']}")
        return bought["sid"], bought["phone_number"]

    # trunk
    def trunk(self, check: bool) -> dict | None:
        for t in self.get(f"{TRUNKING}/Trunks", PageSize=50).get("trunks", []):
            if t.get("friendly_name") == NAME:
                return t
        if check:
            return None
        domain = f"{NAME}-{secrets.token_hex(3)}.pstn.twilio.com"
        t = self.post(f"{TRUNKING}/Trunks", FriendlyName=NAME, DomainName=domain)
        print(f"Created trunk {t['domain_name']}")
        return t

    def credentials(self, trunk_sid: str) -> tuple[str, str]:
        """A credential list for LiveKit's outbound calls, attached to the trunk's termination."""
        username = os.getenv("TWILIO_SIP_USERNAME") or f"{NAME}-livekit"
        password = os.getenv("TWILIO_SIP_PASSWORD")
        lists = self.get(f"{TWILIO}/Accounts/{self.sid}/SIP/CredentialLists.json").get("credential_lists", [])
        cl = next((c for c in lists if c["friendly_name"] == NAME), None)
        if cl is None or not password:
            if cl is None:
                cl = self.post(f"{TWILIO}/Accounts/{self.sid}/SIP/CredentialLists.json", FriendlyName=NAME)
            password = strong_password()
            creds = self.get(f"{TWILIO}/Accounts/{self.sid}/SIP/CredentialLists/{cl['sid']}/Credentials.json")
            for c in creds.get("credentials", []):
                if c["username"] == username:
                    self.http.delete(f"{TWILIO}/Accounts/{self.sid}/SIP/CredentialLists/{cl['sid']}/Credentials/{c['sid']}.json")
            self.post(f"{TWILIO}/Accounts/{self.sid}/SIP/CredentialLists/{cl['sid']}/Credentials.json",
                      Username=username, Password=password)
            save_env("TWILIO_SIP_USERNAME", username)
            save_env("TWILIO_SIP_PASSWORD", password)
        attached = self.get(f"{TRUNKING}/Trunks/{trunk_sid}/CredentialLists").get("credential_lists", [])
        if not any(a["sid"] == cl["sid"] for a in attached):
            self.post(f"{TRUNKING}/Trunks/{trunk_sid}/CredentialLists", CredentialListSid=cl["sid"])
        return username, password

    def origination(self, trunk_sid: str, sip_uri: str) -> None:
        """Inbound: Twilio forwards calls on the number to LiveKit's SIP endpoint."""
        target = f"{sip_uri if sip_uri.startswith('sip:') else 'sip:' + sip_uri};transport=tcp"
        urls = self.get(f"{TRUNKING}/Trunks/{trunk_sid}/OriginationUrls").get("origination_urls", [])
        if any(u["sip_url"] == target for u in urls):
            return
        self.post(f"{TRUNKING}/Trunks/{trunk_sid}/OriginationUrls", FriendlyName="livekit", SipUrl=target,
                  Priority="1", Weight="1", Enabled="true")
        print(f"Origination set to {target}")

    def attach_number(self, trunk_sid: str, number_sid: str) -> None:
        attached = self.get(f"{TRUNKING}/Trunks/{trunk_sid}/PhoneNumbers").get("phone_numbers", [])
        if not any(a["sid"] == number_sid for a in attached):
            self.post(f"{TRUNKING}/Trunks/{trunk_sid}/PhoneNumbers", PhoneNumberSid=number_sid)
            print("Number attached to the trunk")


async def livekit_setup(number: str, domain: str, username: str, password: str, check: bool) -> None:
    lk = api.LiveKitAPI(need("LIVEKIT_URL"), need("LIVEKIT_API_KEY"), need("LIVEKIT_API_SECRET"))
    try:
        outbound = [t for t in (await lk.sip.list_outbound_trunk(api.ListSIPOutboundTrunkRequest())).items if t.name == NAME]
        inbound = [t for t in (await lk.sip.list_inbound_trunk(api.ListSIPInboundTrunkRequest())).items if t.name == NAME]
        rules = [r for r in (await lk.sip.list_dispatch_rule(api.ListSIPDispatchRuleRequest())).items if r.name == NAME]
        print(f"LiveKit: outbound trunk {'yes' if outbound else 'no'}, inbound trunk {'yes' if inbound else 'no'}, "
              f"dispatch rule {'yes' if rules else 'no'}")
        if check:
            return
        for t in outbound:   # recreate so the password always matches Twilio's credential list
            await lk.sip.delete_trunk(api.DeleteSIPTrunkRequest(sip_trunk_id=t.sip_trunk_id))
        out = await lk.sip.create_outbound_trunk(api.CreateSIPOutboundTrunkRequest(trunk=api.SIPOutboundTrunkInfo(
            name=NAME, address=edge_address(domain), numbers=[number], auth_username=username, auth_password=password)))
        save_env("LIVEKIT_SIP_OUTBOUND_TRUNK_ID", out.sip_trunk_id)
        if inbound:
            in_id = inbound[0].sip_trunk_id
        else:
            created = await lk.sip.create_inbound_trunk(api.CreateSIPInboundTrunkRequest(
                trunk=api.SIPInboundTrunkInfo(name=NAME, numbers=[number])))
            in_id = created.sip_trunk_id
        if not rules:
            await lk.sip.create_dispatch_rule(api.CreateSIPDispatchRuleRequest(dispatch_rule=api.SIPDispatchRuleInfo(
                name=NAME, trunk_ids=[in_id],
                rule=api.SIPDispatchRule(dispatch_rule_individual=api.SIPDispatchRuleIndividual(room_prefix="call-")),
                room_config=api.RoomConfiguration(agents=[api.RoomAgentDispatch(
                    agent_name=os.getenv("AGENT_NAME", "sevamitra"), metadata='{"channel": "phone"}')]))))
        print(f"LiveKit outbound trunk {out.sip_trunk_id}, inbound trunk {in_id}, dispatch rule ready")
    finally:
        await lk.aclose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Show what exists; change nothing")
    args = parser.parse_args()

    tw = Twilio(need("TWILIO_ACCOUNT_SID"), need("TWILIO_AUTH_TOKEN"))
    # The SIP URI routes incoming calls into LiveKit; `--check` changes nothing, so it does
    # not need it (LifeCall only places outgoing calls).
    sip_uri = "" if args.check else need("LIVEKIT_SIP_URI")
    number = tw.phone_number(args.check)
    trunk = tw.trunk(args.check)
    print(f"Twilio: number {number[1] if number else 'none'}, trunk {trunk['domain_name'] if trunk else 'none'}")
    if args.check:
        asyncio.run(livekit_setup("", "", "", "", check=True))
        return
    assert number and trunk
    save_env("TWILIO_PHONE_NUMBER", number[1])
    username, password = tw.credentials(trunk["sid"])
    tw.origination(trunk["sid"], sip_uri)
    tw.attach_number(trunk["sid"], number[0])
    asyncio.run(livekit_setup(number[1], trunk["domain_name"], username, password, check=False))
    print(f"\nDone. Calls to {number[1]} reach SevaMitra; outbound calls go out through the trunk.")


if __name__ == "__main__":
    main()
