"""The SMS to the requester once a hold is verified (build/HLD.md section 4 step 9, LLD section 6).

Only `notify_requester` sends, and only through `can_message`. The text is built here, by code,
from the facility's directory entry and the calls' confirmed facts: the SMS states nothing that
was not confirmed on a call. A simulated blood bank's answer is labelled as such in the SMS.

    Twilio Programmable Messaging, REST: POST /2010-04-01/Accounts/{sid}/Messages.json
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from backend.settings import Settings

IST = timezone(timedelta(hours=5, minutes=30))
TWILIO_URL = "https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
_DURATION = re.compile(r"\b(hour|hr|minute|min)s?\b", re.IGNORECASE)


def clock(at: datetime | str | None) -> str:
    """'4:35 pm' in India time, from a datetime or an ISO string."""
    if at is None:
        at = datetime.now(timezone.utc)
    if isinstance(at, str):
        at = datetime.fromisoformat(at)
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at.astimezone(IST).strftime("%I:%M %p").lstrip("0").lower()


def ago(at: datetime | str | None, now: datetime | None = None) -> str:
    """When something happened, as people say it on the phone: "about 25 minutes ago", or the clock
    time once it is more than an hour and a half back. Gemini Live read "4:24 pm" aloud in mixed-up
    Telugu number words (call 4fd4, 5 Dec); a relative time is also what a caller would say."""
    if at is None:
        return ""
    if isinstance(at, str):
        at = datetime.fromisoformat(at)
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    minutes = round(((now or datetime.now(timezone.utc)) - at).total_seconds() / 60)
    if minutes < 2:
        return "a couple of minutes ago"
    if minutes <= 90:
        return f"about {5 * max(1, round(minutes / 5))} minutes ago" if minutes > 7 else f"about {minutes} minutes ago"
    return f"at {clock(at)}"


def map_link(facility: dict[str, Any]) -> str:
    if facility.get("lat") is None or facility.get("lng") is None:
        return ""
    link = f"https://www.google.com/maps/search/?api=1&query={facility['lat']},{facility['lng']}"
    return link + (f"&query_place_id={facility['place_id']}" if facility.get("place_id") else "")


def confirmed(call: dict[str, Any] | None, name: str) -> str:
    """A confirmed fact's value from a call's verified outcome, or ''."""
    for fact in ((call or {}).get("outcome") or {}).get("facts", []):
        if fact.get("name") == name and fact.get("confirmed") and str(fact.get("value", "")).strip():
            return str(fact["value"]).strip()
    return ""


def _units(units: str) -> str:
    return f"{units} unit" if units.strip() == "1" else f"{units} units"


def hold_sms(facility: dict[str, Any], need: dict[str, Any], *, availability: dict[str, Any],
             hold_call: dict[str, Any] | None, settings: Settings, patient: str = "") -> str:
    """The SMS to the requester (the family who asked for the blood). It opens with "For your
    request" so they know what it answers, and gives the patient's name the units are kept under,
    which they say at the counter. With a hold call it states the hold as confirmed; without one
    (the coordinator chose to send the details only) it says the blood is available but not kept."""
    simulated = (hold_call or availability).get("mode") == "simulated"
    what = f"{need['group']} {need['component']}"
    name = facility["name"]
    if hold_call:
        units = confirmed(hold_call, "units_held") or str(need["units"])
        until = confirmed(hold_call, "hold_until")
        when = clock(hold_call.get("verified_at"))
        if until and _DURATION.search(until):
            kept = f" for {until} from {when}"
        elif until:
            kept = f" until {until}"
        else:
            kept = ""
        who = f" for {patient}" if patient else ""
        head = f"For your request: {_units(units)} {what} kept aside{who} at {name}{kept}."
        if patient:
            head += " Give this name at the counter."
    else:
        units = confirmed(availability, "units")
        head = (f"For your request: {what} available at {name}{f' ({_units(units)})' if units else ''}, "
                "but not kept aside. Call them before you go.")
    documents = confirmed(hold_call, "documents") or confirmed(availability, "documents")
    limit = int((settings.raw.get("messages") or {}).get("address_max_chars", 120))
    address = " ".join(str(facility.get("address", "")).split())
    address = address if len(address) <= limit else address[: limit - 3].rstrip(" ,") + "..."
    label = "LifeCall TEST (simulated blood bank, not real)" if simulated else "LifeCall (test mode)"
    parts = [label, head]
    if address:
        parts.append(f"Address: {address}.")
    if link := map_link(facility):
        parts.append(f"Map: {link}")
    parts.append(f"Bring: {documents}." if documents else "Ask the centre what to bring.")
    return "\n".join(parts)


def send_sms(to: str, body: str, settings: Settings, *, http: httpx.Client | None = None) -> dict[str, Any]:
    """Send one SMS with Twilio. Returns {"status", "sid"} or {"status": "failed", "error"}."""
    s = settings.secrets
    if not (s.twilio_account_sid and s.twilio_auth_token and s.twilio_phone_number):
        return {"status": "failed", "error": "Twilio account, token or sender number not set"}
    client = http or httpx.Client(timeout=20)
    try:
        response = client.post(TWILIO_URL.format(sid=s.twilio_account_sid),
                               auth=(s.twilio_account_sid, s.twilio_auth_token),
                               data={"To": to, "From": s.twilio_phone_number, "Body": body})
        data = response.json()
        if response.status_code >= 300:
            return {"status": "failed", "error": f"{data.get('code', response.status_code)}: {data.get('message', '')}"[:200]}
        return {"status": data.get("status", "queued"), "sid": data.get("sid", "")}
    except Exception as exc:  # noqa: BLE001  (shown in the console; the SMS preview still stands)
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"[:200]}
    finally:
        if http is None:
            client.close()
