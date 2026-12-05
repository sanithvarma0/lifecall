"""Simulated blood banks: which behaviour each plays, and the persona it is given
(build/LLD.md, section 5.3). The behaviours and their requirements are data in
voice/personas.yaml; this file only picks and fills them in.

LLD's signature takes Facility, StockHint and ParsedRequest models, which arrive with the
batch (S2) and intake (S3); until then the facility, area and need are passed as values.
"""

from __future__ import annotations

import random
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel

from backend.settings import ROOT, get_settings

PERSONAS_PATH = ROOT / "voice" / "personas.yaml"


class Persona(BaseModel):
    """Everything the facility worker is given. It sees nothing else of LifeCall's data."""

    facility_name: str
    area: str = ""
    language: Literal["te", "hi", "en"]
    group: str
    component: str
    stock: int
    hold_hours: int
    documents: list[str]
    staff_name: str
    gender: Literal["female", "male"]
    behaviour: str


@lru_cache
def load_personas(path: Path = PERSONAS_PATH) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def behaviour_names() -> list[str]:
    return list(load_personas()["behaviours"])


def assign_behaviours(n: int, *, demo_script: bool, rng: random.Random | None = None) -> list[str]:
    """Behaviours for n simulated calls. The demo uses config.yaml's fixed order, so a
    recorded run is repeatable; otherwise they are drawn by weight."""
    if demo_script:
        order = get_settings().raw["demo"]["behaviours"]
        return [order[i % len(order)] for i in range(n)]
    rng = rng or random.Random()
    behaviours = load_personas()["behaviours"]
    names = list(behaviours)
    return rng.choices(names, weights=[behaviours[b].get("weight", 1) for b in names], k=n)


def _behaviour(name: str) -> dict[str, Any]:
    """An availability behaviour or a hold behaviour (voice/personas.yaml)."""
    data = load_personas()
    found = data["behaviours"].get(name) or (data.get("hold_behaviours") or {}).get(name)
    if found is None:
        raise ValueError(f"unknown behaviour {name!r}")
    return found


def build_persona(facility_name: str, need: dict[str, Any], behaviour: str, language: str, *,
                  area: str = "", stock_hint: int | None = None,
                  rng: random.Random | None = None) -> Persona:
    data = load_personas()
    spec = _behaviour(behaviour)
    rng = rng or random.Random()
    defaults = data["defaults"]
    stock = defaults["stock"] if stock_hint is None else max(0, stock_hint)
    stock = spec.get("stock", stock)
    gender = rng.choice(["female", "male"])
    return Persona(facility_name=facility_name, area=area, language=language, group=str(need["group"]),
                   component=str(need["component"]), stock=stock, hold_hours=defaults["hold_hours"],
                   documents=list(data["documents"]),
                   staff_name=rng.choice(data["staff_names"][gender]), gender=gender, behaviour=behaviour)


def persona_instructions(persona: Persona) -> str:
    """The facility worker's instructions: requirements only, filled in from the persona."""
    data = load_personas()
    fill = {"stock": persona.stock, "hold_hours": persona.hold_hours,
            "documents": ", ".join(persona.documents), "staff_name": persona.staff_name}
    conduct = [line.format(**fill) for line in data["conduct"]]
    rules = [line.format(**fill) for line in _behaviour(persona.behaviour)["requirements"]]
    language = {"te": "Telugu", "hi": "Hindi", "en": "English"}[persona.language]
    where = f"{persona.facility_name}, {persona.area}" if persona.area else persona.facility_name
    return "\n".join([
        "# Who you are",
        f"Blood bank: {where}. Requested by the caller: {persona.group}, {persona.component}.",
        f"Start in {language}.",
        "# How to behave",
        *[f"- {line}" for line in conduct],
        "# This call",
        *[f"- {line}" for line in rules],
    ])
