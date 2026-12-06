"""The request, by voice or text, as a structured need (build/LLD.md section 4; S3.4).

Gemini (structured output) reads the coordinator's words, in Telugu, Hindi, English or a mix,
and returns the blood group, component, units, area and urgency, plus the words it heard.
Anything not stated is left empty and listed in `missing`: the group is never guessed. The
console reads the result back for the coordinator to confirm before any call (S5); the area
is geocoded with Google Places here.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.llm import Gemini
from backend.settings import Settings, get_settings
from backend.sources.eraktkosh import COMPONENT_CODES, GROUP_CODES
from backend.sources.places import HYDERABAD, MAX_KM_FROM_CITY, haversine_km

INSTRUCTIONS = """You read a request for emergency blood, spoken or typed by a hospital coordinator or a
patient's family in Hyderabad, in Telugu, Hindi, English or a mix of them.

Return what they asked for:
- group: one of the codes given, e.g. "O negative" is O-, "B positive" is B+, "Bombay" groups are Oh+ / Oh-.
- component: one of the codes given. Packed red cells, PRBC, PCV and red cells are PRBC; whole blood is
  whole_blood; SDP or apheresis platelets are platelets_sdp; RDP or random platelets are platelets_rdp;
  plasma or FFP is ffp; cryo is cryoprecipitate (cryo).
- units: the number of units asked for.
- area_text: the place or hospital they named, as they said it, in English letters. If they name no
  place, or only say where they are ("near me", "here", "nearby", "ఇక్కడ", "నా దగ్గర", "यहाँ", "मेरे पास"),
  leave it empty: the console already knows their location.
- urgency: "now" unless they said later today.
- language: the language they mostly spoke (te, hi or en).
- transcript: their words as you heard them, in the script they were spoken in.
- missing: every one of group, component, units, area_text they did not clearly state.
Never guess: leave a field empty and list it in missing rather than assume it."""


class IntakeResult(BaseModel):
    group: str | None = None
    component: str | None = None
    units: int | None = None
    area_text: str | None = None
    urgency: Literal["now", "today"] = "now"
    language: Literal["te", "hi", "en"] = "te"
    transcript: str = ""
    missing: list[str] = Field(default_factory=list)
    lat: float | None = None
    lng: float | None = None
    place_name: str | None = None

    @property
    def complete(self) -> bool:
        return not self.missing and self.lat is not None


def schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "group": {"type": ["string", "null"], "enum": [*GROUP_CODES, None]},
            "component": {"type": ["string", "null"], "enum": [*COMPONENT_CODES, None]},
            "units": {"type": ["integer", "null"]},
            "area_text": {"type": ["string", "null"]},
            "urgency": {"type": "string", "enum": ["now", "today"]},
            "language": {"type": "string", "enum": ["te", "hi", "en"]},
            "transcript": {"type": "string"},
            "missing": {"type": "array", "items": {"type": "string",
                                                   "enum": ["group", "component", "units", "area_text"]}},
        },
        "required": ["group", "component", "units", "area_text", "urgency", "language", "transcript", "missing"],
    }


def check(raw: dict[str, Any]) -> IntakeResult:
    """The model's answer, with code checks: codes must be known, units positive, and anything
    empty is listed as missing whatever the model said."""
    result = IntakeResult(**{k: v for k, v in raw.items() if k in IntakeResult.model_fields})
    if result.group not in GROUP_CODES:
        result.group = None
    if result.component not in COMPONENT_CODES:
        result.component = None
    if result.units is not None and not 1 <= result.units <= 20:
        result.units = None
    missing = [name for name in ("group", "component", "units", "area_text") if not getattr(result, name)]
    result.missing = missing
    return result


def locate(result: IntakeResult, places: Any) -> IntakeResult:
    """Geocode the area with Places; an area outside the prototype's region is treated as missing."""
    if not result.area_text:
        return result
    found = places.search(f"{result.area_text}, Hyderabad")
    if found:
        loc = found[0]["location"]
        point = (loc["latitude"], loc["longitude"])
        if haversine_km(point, HYDERABAD) <= MAX_KM_FROM_CITY:
            result.lat, result.lng = point
            result.place_name = (found[0].get("displayName") or {}).get("text")
            return result
    result.missing.append("area_text")
    return result


def parse(*, text: str | None = None, audio: bytes | None = None, mime_type: str = "audio/wav",
          gemini: Gemini | None = None, settings: Settings | None = None) -> IntakeResult:
    """Read a typed or spoken request. Audio goes to Gemini as audio: no separate speech-to-text."""
    from google.genai import types

    settings = settings or get_settings()
    gemini = gemini or Gemini(settings)
    if audio is not None:
        user: Any = [types.Part.from_bytes(data=audio, mime_type=mime_type),
                     types.Part(text="This is the request, spoken.")]
    elif text:
        user = f"The request, typed: {text}"
    else:
        raise ValueError("give text or audio")
    raw = gemini.json(model=settings.models.writer, system=INSTRUCTIONS, user=user, schema=schema(),
                      thinking_level="LOW")
    return check(raw)
