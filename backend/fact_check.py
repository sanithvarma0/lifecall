"""Whether a fact's value agrees with the words it quotes (build/LLD.md, section 9.2).

One check, used in two places: by the call's record_fact tool, so a wrong value is refused
while the agent can still ask, and by the verifier after the call. Call f26a (6 Dec) showed
why both: the bank said only "unnayandi" (they are there, in Telugu), the agent recorded units = 2
quoting it, was told every fact was found, and hung up while the bank was answering. The
verifier marked it "not confirmed" afterwards, but by then the call was over.

Plain code, no model call, so it is cheap enough to run during a call.
"""

from __future__ import annotations

import re

from backend.models import FactSpec
from backend.text_match import negated, numbers_in

YES = {"yes", "y", "true"}
NO = {"no", "n", "false"}
_HOUR = re.compile(r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?", re.IGNORECASE)


def hours(value: str) -> set[int]:
    """The hour a time value names, in 12- and 24-hour form: "4 pm" and "16:00" -> {4, 16}."""
    match = _HOUR.search(value)
    if match:
        hour = int(match.group(1))
        if (match.group(3) or "").lower().startswith("p") and hour < 12:
            hour += 12
    else:
        found = numbers_in(value)
        if not found:
            return set()
        hour = min(found)
    return {hour, hour % 12, hour % 12 + 12} if hour <= 24 else set()


def check_value(spec: FactSpec, value: str, quote: str) -> str:
    """Why the value does not agree with the quote; empty if it does."""
    if spec.check == "yes_no":
        answer = value.strip().lower()
        if answer in NO:
            return "" if negated(quote) else "recorded as no, but their words do not say no"
        if answer in YES:
            return "recorded as yes, but their words say no" if negated(quote) else ""
        return "value must be yes or no"
    if spec.check == "number":
        wanted = numbers_in(value)
        if not wanted:
            return "value is not a number"
        if wanted == {0} and negated(quote):  # "none left" is a count of 0
            return ""
        return "" if wanted & numbers_in(quote) else "the number is not in their words"
    if spec.check == "time":
        wanted = hours(value)
        if not wanted:
            return "value is not a time"
        return "" if wanted & numbers_in(quote) else "the time is not in their words"
    return ""
