"""Checks the agent's opening before it is spoken (docs/LLD.md, section 9).

The opening is generated while the phone is ringing, so there is time to check
it once against the kind's requirements (what it must say) and its
`opening_must_not` list (what it must not say), and to regenerate it if needed.
A model judges meaning, because the opening is in Telugu or Hindi and the
requirements are in English; no word lists are involved.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.models import ConversationRecord
from voice.engine.kinds import Kind

INSTRUCTIONS = """You check the first thing a caller said when a phone call was picked up.
You get the opening, what it was about, a list of things it MUST do and a list of things it MUST NOT do.
Judge the meaning, in whatever language the opening is in.
Return the number of every MUST item the opening does not do, and of every MUST NOT item it does.
Return empty lists when the opening is fine."""


@dataclass
class OpeningCheck:
    missing: list[str] = field(default_factory=list)  # requirements not met
    broken: list[str] = field(default_factory=list)   # must-not items that were done

    @property
    def ok(self) -> bool:
        return not self.missing and not self.broken

    def feedback(self) -> str:
        """A note for regenerating the opening."""
        parts = []
        if self.missing:
            parts.append("Your opening must also: " + "; ".join(self.missing) + ".")
        if self.broken:
            parts.append("Your opening must not: " + "; ".join(self.broken) + ".")
        return " ".join(parts)


def _schema() -> dict[str, Any]:
    # Items are answered by number, because requirements are free text. `_pick` drops
    # any number that is not on the list.
    numbers = {"type": "array", "items": {"type": "integer"}}
    return {"type": "object", "required": ["missing", "broken"],
            "properties": {"missing": numbers, "broken": numbers}}


def _numbered(values: list[str]) -> str:
    return "\n".join(f"{i}. {value}" for i, value in enumerate(values, start=1))


def _pick(values: list[str], numbers: list[int]) -> list[str]:
    # Keep only numbers that really are on the list, in case a model returns anything else.
    return [values[n - 1] for n in dict.fromkeys(numbers) if isinstance(n, int) and 1 <= n <= len(values)]


def check_opening(opening: str, record: ConversationRecord, kind: Kind, *, client: Any, model: str) -> OpeningCheck:
    context = "\n".join(f"- {label}: {value}" for label, value in record.shareable.items())
    request = (f"Opening:\n{opening}\n\nWhat the call is about:\n{context}\n\n"
               f"MUST:\n{_numbered(record.opening_requirements)}\n\n"
               f"MUST NOT:\n{_numbered(kind.opening_must_not)}")
    # `client` is backend.llm.Gemini (or a test fake with the same `json` method).
    data = client.json(model=model, system=INSTRUCTIONS, user=request, schema=_schema(), thinking_level="LOW")
    return OpeningCheck(missing=_pick(record.opening_requirements, data.get("missing", [])),
                        broken=_pick(kind.opening_must_not, data.get("broken", [])))
