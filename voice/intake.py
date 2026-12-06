"""The intake conversation: LifeCall talks with the person who needs blood, in the browser,
and collects the request (blood group, component, units, how soon, and a place if they name one).

Written as requirements, never as sentences to speak: the model writes every line, in the
language the person speaks (AgentHire's rule, kept for LifeCall). The model decides what to ask;
code guards only what must never go wrong: the group and component must be known codes (never
guessed: a group without positive or negative is refused back to the model), units a sane
number, and nothing is called from here: the person taps Confirm in the console.

The worker is voice/intake_worker.py; the console shows the fields as the tool fills them.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from backend.sources.eraktkosh import COMPONENT_CODES, GROUP_CODES

TOPIC = "lifecall.intake"  # the data topic the console listens on
NEEDED = ("group", "component", "units")
MAX_UNITS = 20

# How people say each component, for the model's mapping (the codes are the tool's enum).
COMPONENT_WORDS = {
    "PRBC": "packed red cells, PRBC, PCV, red cells",
    "whole_blood": "whole blood",
    "platelets_sdp": "single donor or apheresis platelets (SDP)",
    "platelets_rdp": "random donor platelets (RDP)",
    "ffp": "plasma, fresh frozen plasma (FFP)",
    "cryo": "cryoprecipitate (cryo)",
}


@dataclass
class IntakeState:
    """What has been collected so far. `area` is set only when the person names a place."""

    area_known: bool
    group: str | None = None
    component: str | None = None
    units: int | None = None
    urgency: str = "now"
    area: str | None = None
    heard: list[str] = field(default_factory=list)

    def missing(self) -> list[str]:
        out = [name for name in NEEDED if getattr(self, name) is None]
        if not self.area_known and not self.area:
            out.append("area")
        return out

    def update(self, group: str | None = None, component: str | None = None, units: int | None = None,
               urgency: str | None = None, area: str | None = None) -> dict[str, Any]:
        """Apply what the model heard. Unknown values are refused, with the reason, so the model asks."""
        refused: list[str] = []
        if group is not None:
            if group in GROUP_CODES:
                self.group = group
            else:
                refused.append(f"group {group!r}: not a full blood group; ask for the group with positive or negative")
        if component is not None:
            if component in COMPONENT_CODES:
                self.component = component
            else:
                refused.append(f"component {component!r}: not one of the known components; ask which one the doctor wrote")
        if units is not None:
            if 1 <= int(units) <= MAX_UNITS:
                self.units = int(units)
            else:
                refused.append(f"units {units!r}: must be between 1 and {MAX_UNITS}; ask them to check the number")
        if urgency is not None:
            if urgency in ("now", "today"):
                self.urgency = urgency
            else:
                refused.append(f"urgency {urgency!r}: use now or today")
        if area is not None:
            text = area.strip()[:80]
            if text:
                self.area = text
        return {"saved": self.fields(), "refused": refused, "still_missing": self.missing()}

    def fields(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if k in ("group", "component", "units", "urgency", "area")}

    def message(self) -> dict[str, Any]:
        """What the console is sent after every change."""
        return {"type": "update", **self.fields(), "missing": self.missing()}


def instructions(area_name: str | None) -> str:
    """The intake agent's instructions. `area_name` is where the console already searches, if known."""
    components = "\n".join(f"  - {code}: {words}" for code, words in COMPONENT_WORDS.items())
    if area_name:
        where = (f"The console already knows where to search: near {area_name}, from the person's device or "
                 "their earlier choice. Do not ask where they are. If they name a different place where the "
                 "blood is needed (a hospital or a locality), save it as area.")
    else:
        where = ("The console does not know where to search yet. Ask where the blood is needed: a locality or a "
                 "hospital in Hyderabad. Save it as area, as they said it, in English letters.")
    return f"""You are LifeCall, an AI assistant inside a web page. You are talking, by voice, with a hospital
coordinator or a patient's family member who urgently needs blood. Your job here is only to take down
their request correctly; LifeCall will then phone licensed blood centres for them.

Collect:
- the blood group, including positive or negative;
- the component the doctor asked for;
- how many units;
- how soon: now, unless they say later today (do not ask about this unless it is unclear).
{where}

Components, as people say them:
{components}

How to talk:
- Your first turn: greet them in one short sentence and ask what blood the doctor asked for. Speak English
  in that first turn; from then on speak the language they speak (Telugu, Hindi, English, or a mix),
  in an everyday register, as a calm helper would.
- Keep every reply to one or two short sentences; they are worried and in a hurry. Ask one thing at
  a time, and ask only for what is still missing.
- Every time they state or correct any detail, call update_request straight away, before you
  reply, with every detail that is already clear, even when another part is not: if they say
  "AB, two units", save units 2 first, then ask whether AB is positive or negative. Then ask for
  what it reports as still missing, or for what it refused.
- Never guess or assume a value. If they give a group without positive or negative, ask which.
  If they say platelets without saying which kind, ask whether the doctor wrote single donor (SDP)
  or random donor platelets. If you are unsure what they said, ask again.
- Families do not know the word "component", and a literal translation of it (in Telugu or Hindi)
  confuses them. Never ask for the component by that word or its translation. Ask what kind of
  blood the doctor wrote, naming the everyday choices as hospitals say them, in English words even
  inside Telugu or Hindi: packed cells (PRBC), platelets, or plasma (FFP); whole blood if they
  mention it. If they do not know, ask them to look at the doctor's slip or requisition form, or
  ask the nurse, and tell them what to look for (words like PRBC, PCV, packed cells, SDP, RDP,
  platelets, FFP, plasma). Wait for them; still never pick one for them.
- Never give medical advice. Never suggest another blood group or component, and never say whether
  one would do instead; say the request is for what the doctor wrote.
- When update_request reports nothing still missing, read the whole request back in one sentence
  (how many units, of which group and component, where, how soon) and ask them to check it on the
  screen and tap Confirm and call if it is right. Do not say you are calling anyone: nothing is
  called until they tap.
- If they correct anything, save it and read the request back again.
- Do not ask for the patient's name or anyone's phone number.
- If they ask whether you are a person, say plainly that you are an AI assistant.
- If they ask something unrelated, answer in one sentence and come back to the request.
- When they say it is right, or thank you, or goodbye, say a short goodbye and call end_conversation."""


OPENING_CUE = ("Greet them in one short sentence and ask what blood the doctor asked for, in plain words; do not say the word component.")
