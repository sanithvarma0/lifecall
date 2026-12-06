"""Who may be dialled and texted (build/HLD.md section 6, LLD section 2). Ported from AgentHire's
`can_dial`, with LifeCall's allow-list and per-request limits.

Only the batch (`place_calls_batch` and `request_hold`) dials, and only through
`can_dial`. It is a pure function so every rule is tested; the batch writes each decision,
allowed or refused, to the audit log.

By default a real call rings one of the builder's own test phones (ALLOWED_NUMBERS,
DEMO_ROUTE_PHONE first), and with test mode off nothing is dialled at all. Each real call running
at the same time takes a different phone, so two real calls ring two phones, never the same one
twice. A judge (backend/judge.py) may instead have the call ring their own mobile
(`my_phone`), or ring the real blood bank (`real`): availability calls only, never a hold, and at
most `judge.real_live_max` real blood-bank calls at once across the site.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Literal

from backend.jobs.refresh import normalise_phone
from backend.settings import Settings

Mode = Literal["real", "simulated"]
RETRYABLE = {"no_answer", "busy"}  # call states that allow the single retry


@dataclass(frozen=True)
class DialDecision:
    allowed: bool
    reason: str = ""
    dial_to: str = ""         # the phone that will ring (real calls only)
    answered_by: str = ""     # builder_test_mode | judge_phone | real_facility | simulated

    def audit_entry(self, facility_id: str, request_id: str, mode: Mode) -> dict[str, Any]:
        masked = f"{self.dial_to[:-4]}****" if self.dial_to else ""
        return {"action": "can_dial", "facility_id": facility_id, "request_id": request_id, "mode": mode,
                "allowed": self.allowed, "reason": self.reason, "dial_to_masked": masked,
                "answered_by": self.answered_by}


def route_phones(settings: Settings) -> list[str]:
    """The builder's own phones that a real call may ring, DEMO_ROUTE_PHONE first."""
    phones: list[str] = []
    for raw in [settings.demo_route_phone, *settings.allowed_numbers]:
        number, _ = normalise_phone(raw or "")
        if number and number not in phones:
            phones.append(number)
    allowed = {normalise_phone(n)[0] for n in settings.allowed_numbers}
    return [p for p in phones if p in allowed]


AVAILABILITY = "blood_bank_availability"
HOLD = "hold_request"


def can_dial(facility: dict[str, Any], mode: Mode, *, request_calls: Iterable[dict[str, Any]],
             lines_in_use: Iterable[str], settings: Settings, kind: str = AVAILABILITY,
             call_mode: str = "demo", judge_phone: str = "", facility_phone: str = "",
             live_real: int = 0) -> DialDecision:
    """Whether this facility may be called for this request now, and how. Checks, in order:

    1. The facility is on the allow-list: an active e-RaktKosh blood centre, not do-not-call.
    2. Test mode is on (the master switch: off, nothing is dialled).
    3. The request has not used up its calls.
    4. At most one call per facility per request, plus one retry after no answer or busy.
    5. A real call needs a free phone: in `my_phone` mode the judge's (`judge_phone`, checked when
       the request was admitted); in `real` mode the blood bank's own (`facility_phone`), only for
       an availability call and only while fewer than `judge.real_live_max` are ringing
       (`live_real`); otherwise one of the builder's test phones.
    """
    if facility.get("source") != "eraktkosh" or not facility.get("active"):
        return DialDecision(False, "not on the allow-list: only active e-RaktKosh blood centres are called")
    if facility.get("do_not_call"):
        return DialDecision(False, "this facility asked not to be called again")
    if not settings.test_mode:
        return DialDecision(False, "test mode is off: this prototype never dials a real facility")

    calls = list(request_calls)
    limit = settings.calls.max_per_request
    if len(calls) >= limit:
        return DialDecision(False, f"this request has used all {limit} of its calls")
    # Each kind of call is counted on its own: a hold call follows an availability call to the
    # same centre (S6), and is itself allowed once, plus a retry after no answer.
    earlier = [c for c in calls if c.get("facility_id") == facility.get("id")
               and c.get("kind", AVAILABILITY) == kind]
    if len(earlier) >= 2:
        return DialDecision(False, "already called twice for this request")
    if earlier and earlier[-1].get("status") not in RETRYABLE:
        return DialDecision(False, "already called for this request (only a no-answer or busy call is retried)")

    if mode == "simulated":
        return DialDecision(True, "", "", "simulated")
    in_use = set(lines_in_use)
    if call_mode == "my_phone":
        if not judge_phone:
            return DialDecision(False, "no judge's phone for this request")
        if judge_phone in in_use:
            return DialDecision(False, "the judge's phone is already on a call")
        return DialDecision(True, "", judge_phone, "judge_phone")
    if call_mode == "real":
        if kind != AVAILABILITY:
            return DialDecision(False, "real blood banks get availability calls only, never a hold call, in a test")
        number, valid = normalise_phone(facility_phone or "")
        if not number or not valid:
            return DialDecision(False, "no valid phone number for this blood bank")
        if number in in_use:
            return DialDecision(False, "this blood bank's number is already on a call")
        limit = int((settings.raw.get("judge") or {}).get("real_live_max", 3))
        if live_real >= limit:
            return DialDecision(False, f"{limit} real blood-bank calls are already ringing; try again shortly")
        return DialDecision(True, "", number, "real_facility")
    free = [p for p in route_phones(settings) if p not in in_use]
    if not free:
        phones = len(route_phones(settings))
        return DialDecision(False, f"no free test phone: {phones} configured, all in use"
                            if phones else "no test phone: DEMO_ROUTE_PHONE must be one of ALLOWED_NUMBERS")
    return DialDecision(True, "", free[0], "builder_test_mode")


@dataclass(frozen=True)
class MessageDecision:
    allowed: bool
    reason: str = ""
    send_to: str = ""          # the phone the SMS goes to (a test phone in test mode)
    preview_only: bool = False  # allowed, but config says show it in the console without sending

    def audit_entry(self, request_id: str, facility_id: str) -> dict[str, Any]:
        masked = f"{self.send_to[:-4]}****" if self.send_to else ""
        return {"action": "can_message", "request_id": request_id, "facility_id": facility_id,
                "allowed": self.allowed, "reason": self.reason, "send_to_masked": masked,
                "preview_only": self.preview_only}


def can_message(*, request_messages: int, settings: Settings) -> MessageDecision:
    """Whether the requester may be sent an SMS for this request now, and to which phone. Checks:

    1. Test mode is on. This prototype texts only the builder's own phones.
    2. The request has not used up its messages (`messages.max_per_request`).
    3. A test phone is set (DEMO_ROUTE_PHONE, one of ALLOWED_NUMBERS).

    With `messages.sms_enabled: false` the SMS is allowed but only shown in the console.
    """
    rules = settings.raw.get("messages") or {}
    if not settings.test_mode:
        return MessageDecision(False, "test mode is off: this prototype texts only the builder's test phone")
    limit = int(rules.get("max_per_request", 2))
    if request_messages >= limit:
        return MessageDecision(False, f"this request has used all {limit} of its messages")
    phones = route_phones(settings)
    if not phones:
        return MessageDecision(False, "no test phone: DEMO_ROUTE_PHONE must be one of ALLOWED_NUMBERS")
    return MessageDecision(True, "", phones[0], preview_only=not rules.get("sms_enabled", False))
