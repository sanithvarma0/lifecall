"""A code check on the ADK agent's summary: the agent writes it, code makes sure it states no
number the calls did not confirm (5 Dec: it wrote "hold possible for 2 hours" when no hold
time was confirmed).

Each number is checked with what it counts: "N units" must be a confirmed unit count or the
units requested; "N hours", "N pm" and the like must be a confirmed hold time. Other numbers
(list numbering, distances in km) are not facts about stock. If the summary fails, it is
replaced by one built in code from the verified outcomes. The summary is console text, in
English, so the unit words below are the console's, not a call language's.
"""

from __future__ import annotations

import re
from typing import Any

from backend.text_match import numbers_in

_COUNTED = re.compile(r"(\d+)\s*(units?|hours?|hrs?|minutes?|mins?|a\.?m\.?|p\.?m\.?|o'?clock)\b", re.IGNORECASE)
MAX_LINES = 3


def _kind(word: str) -> str:
    return "units" if word.lower().startswith("unit") else "time"


def allowed_numbers(outcomes: list[dict[str, Any]], need: dict[str, Any]) -> dict[str, set[int]]:
    """Numbers the summary may use, by what they count, from confirmed facts only."""
    allowed: dict[str, set[int]] = {"units": {int(need.get("units") or 0)}, "time": set()}
    for outcome in outcomes:
        for fact in outcome.get("confirmed_facts", []):
            values = numbers_in(str(fact.get("value", ""))) | numbers_in(str(fact.get("quote", "")))
            if fact.get("name") in ("units", "units_held"):
                allowed["units"] |= values
            elif fact.get("name") == "hold_until":
                allowed["time"] |= values | {v % 12 for v in values} | {v % 12 + 12 for v in values}
    return allowed


def unconfirmed(summary: str, outcomes: list[dict[str, Any]], need: dict[str, Any]) -> list[str]:
    """The counted numbers in the summary that no confirmed fact backs, e.g. ["2 hours"]."""
    allowed = allowed_numbers(outcomes, need)
    return [m.group(0) for m in _COUNTED.finditer(summary)
            if int(m.group(1)) not in allowed[_kind(m.group(2))]]


def built_summary(outcomes: list[dict[str, Any]]) -> str:
    """A summary from the verified outcomes alone: confirmed centres first, at most three lines."""
    order = sorted(outcomes, key=lambda o: o.get("outcome") != "available")
    lines = []
    for i, o in enumerate(order[:MAX_LINES], 1):
        facts = ", ".join(f"{f['name'].replace('_', ' ')}: {f['value']}" for f in o.get("confirmed_facts", []))
        lines.append(f"{i}. {o['name']}: {(o.get('outcome') or o.get('status') or 'no result').replace('_', ' ')}"
                     f"{'; ' + facts if facts else ''} (answered by {o.get('answered_by', 'unknown')}).")
    return "\n".join(lines) or "No centre confirmed."


def checked_summary(summary: str, outcomes: list[dict[str, Any]], need: dict[str, Any]) -> tuple[str, list[str]]:
    """The summary to show, and what was wrong with the agent's (empty if it passed)."""
    if not summary.strip():
        return built_summary(outcomes), ["the agent wrote no summary"]
    problems = unconfirmed(summary, outcomes, need)
    return (built_summary(outcomes), problems) if problems else (summary, [])
