"""How judges may test LifeCall's calls (builder's decisions, 6 Dec). Three call modes, chosen in
the console's pop-up:

    demo      simulated blood banks only (the default)
    my_phone  the visitor's own Indian mobile rings as the top-ranked blood bank; the rest are simulated
    real      up to `judge.real_per_request` real blood banks near the search point are phoned with an
              AI's enquiry that never claims a patient is waiting (voice/kinds.yaml,
              blood_bank_test_check); never a hold call

The builder chose no PIN: only judges get the link. So every limit is site-wide and daily: phone
tests in all and per number, real requests, and at most `judge.real_live_max` real blood-bank
calls ringing at once (backend/batch.py). The counts live in this process's memory, which is the
one API process that places every call, and restart each day. `can_dial` still decides every call.
"""

from __future__ import annotations

import threading
from datetime import date
from typing import Literal

import phonenumbers

from backend.settings import Settings

CallMode = Literal["demo", "my_phone", "real"]


class Refused(ValueError):
    """Why a test mode was refused, in words for the console."""


_lock = threading.Lock()
_day = date.min
_real_requests = 0
_phone_requests: dict[str, int] = {}


def rules(settings: Settings) -> dict[str, int | bool]:
    raw = settings.raw.get("judge") or {}
    return {"enabled": bool(raw.get("enabled", False)),
            "real_per_request": int(raw.get("real_per_request", 3)),
            "real_live_max": int(raw.get("real_live_max", 3)),
            "real_requests_per_day": int(raw.get("real_requests_per_day", 8)),
            "phone_requests_per_day": int(raw.get("phone_requests_per_day", 15)),
            "phone_requests_per_number": int(raw.get("phone_requests_per_number", 5))}


def indian_mobile(raw: str) -> str | None:
    """The number in E.164 if it is a valid Indian mobile, else None."""
    try:
        number = phonenumbers.parse((raw or "").strip(), "IN")
    except phonenumbers.NumberParseException:
        return None
    if number.country_code != 91 or not phonenumbers.is_valid_number(number):
        return None
    if phonenumbers.number_type(number) not in (phonenumbers.PhoneNumberType.MOBILE,
                                                phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE):
        return None
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


def _new_day() -> None:
    global _day, _real_requests
    today = date.today()
    if today != _day:
        _day, _real_requests = today, 0
        _phone_requests.clear()


def admit(mode: CallMode, phone: str, settings: Settings) -> str:
    """Check a request's test mode before it starts, and count it. Returns the phone to ring in
    E.164 for my_phone, else "". Raises Refused with the reason."""
    if mode == "demo":
        return ""
    limits = rules(settings)
    if not limits["enabled"]:
        raise Refused("Judge testing is switched off on this server.")
    if not settings.test_mode:
        raise Refused("Test mode is off, so this server places no calls at all.")
    with _lock:
        _new_day()
        if mode == "my_phone":
            number = indian_mobile(phone)
            if number is None:
                raise Refused("Give an Indian mobile number, such as 98xxxxxxxx.")
            if sum(_phone_requests.values()) >= limits["phone_requests_per_day"]:
                raise Refused("Today's phone tests are used up. Simulated blood banks still work.")
            if _phone_requests.get(number, 0) >= limits["phone_requests_per_number"]:
                raise Refused(f"This number has had its {limits['phone_requests_per_number']} test calls today.")
            _phone_requests[number] = _phone_requests.get(number, 0) + 1
            return number
        global _real_requests
        if _real_requests >= limits["real_requests_per_day"]:
            raise Refused("Today's real blood-bank calls are used up. Try Ring my phone instead.")
        _real_requests += 1
        return ""


def reset_for_tests() -> None:
    global _day, _real_requests
    with _lock:
        _day, _real_requests = date.min, 0
        _phone_requests.clear()
