"""Finding and ranking blood centres for a request (build/LLD.md section 7, HLD section 4).

    find        active, geocoded, dialable centres within the radius, nearest first
    stock_hints e-RaktKosh stock for the need, matched to centres by name (a ranking hint
                only; never shown as an answer)
    rank        the LLD section 7 score, with its reasons; weights in config.yaml `ranking`
    build_batch the top n, each checked fresh against Google Places (permanently closed ones
                are skipped). Phone numbers from Places are never stored (Places terms).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from backend.sources.places import haversine_km, name_score

GEOCODED = {"matched", "matched_weak"}


@dataclass
class Hint:
    available: bool
    units: int | None
    age_min: float | None    # None when the portal gives no time; 0 for "live stock"
    portal_name: str


@dataclass
class Ranked:
    facility_id: str
    score: float
    distance_km: float
    reasons: list[str] = field(default_factory=list)


def find(facilities: Iterable[dict[str, Any]], lat: float, lng: float, radius_km: float) -> list[dict[str, Any]]:
    """Centres within radius_km that can be called: active, geocoded, with a valid phone, not do-not-call."""
    found = []
    for f in facilities:
        if not f.get("active") or f.get("do_not_call") or not f.get("phone_valid"):
            continue
        if f.get("geo_status") not in GEOCODED or f.get("lat") is None:
            continue
        km = haversine_km((lat, lng), (f["lat"], f["lng"]))
        if km <= radius_km:
            found.append({**f, "distance_km": round(km, 2)})
    return sorted(found, key=lambda f: f["distance_km"])


def match_hints(facilities: Iterable[dict[str, Any]], rows_by_district: dict[int, list[Any]], group: str,
                now: datetime, min_score: int) -> dict[str, Hint]:
    """Each centre's e-RaktKosh stock row, by best name match within its district."""
    hints: dict[str, Hint] = {}
    for f in facilities:
        rows = rows_by_district.get(f.get("district_code"), [])
        best = max(rows, key=lambda r: name_score(f["name"], r.name), default=None)
        if best is None or name_score(f["name"], best.name) < min_score:
            continue
        units = best.units_by_group.get(group)
        if best.live:
            age = 0.0
        elif best.portal_updated_at:
            updated = best.portal_updated_at
            if updated.tzinfo is None:
                updated = updated.replace(tzinfo=timezone.utc)
            age = max(0.0, (now - updated).total_seconds() / 60)
        else:
            age = None
        hints[f["id"]] = Hint(available=bool(units) or (units is None and best.available), units=units,
                              age_min=age, portal_name=best.name)
    return hints


def stock_hints(facilities: list[dict[str, Any]], group: str, component: str, source: Any, settings: Any,
                now: datetime | None = None) -> dict[str, Hint]:
    """Fetch e-RaktKosh stock for the districts these centres are in, and match it to them."""
    now = now or datetime.now(timezone.utc)
    rows = {d: source.stock(d, group, component) for d in sorted({f["district_code"] for f in facilities})}
    return match_hints(facilities, rows, group, now, settings.raw["ranking"]["hint_name_match"])


def history(calls: Iterable[dict[str, Any]], group: str, component: str) -> tuple[dict[str, datetime],
                                                                                 dict[str, datetime]]:
    """Our own latest verified "available" and "not available" for this need, by facility.
    Real calls only: a simulated blood bank's answer is never our knowledge of a real centre
    (5 Dec: a simulated "available" ranked Medicover first in the next real batch)."""
    confirmed: dict[str, datetime] = {}
    said_no: dict[str, datetime] = {}
    for call in calls:
        if call.get("mode") != "real" or call.get("group") != group or call.get("component") != component:
            continue
        target = {"available": confirmed, "not_available": said_no}.get(call.get("verified_outcome"))
        at = call.get("updated_at") or call.get("created_at")
        if target is None or at is None:
            continue
        target[call["facility_id"]] = max(at, target.get(call["facility_id"], at))
    return confirmed, said_no


def rank(facilities: Iterable[dict[str, Any]], hints: dict[str, Hint], *, confirmed_at: dict[str, datetime],
         said_no_at: dict[str, datetime], settings: Any, now: datetime | None = None) -> list[Ranked]:
    """Score each centre (LLD section 7). `confirmed_at`: our latest verified "available" for this
    need, by facility; `said_no_at`: our latest verified "not available"."""
    w = settings.raw["ranking"]
    now = now or datetime.now(timezone.utc)
    ranked = []
    for f in facilities:
        said_no = said_no_at.get(f["id"])
        if said_no and now - said_no < timedelta(minutes=w["recent_no_min"]):
            continue
        reasons, score = [], 0.0
        confirmed = confirmed_at.get(f["id"])
        if confirmed and now - confirmed < timedelta(minutes=w["fresh_confirm_min"]):
            score += w["confirm_weight"]
            reasons.append(f"we confirmed it {int((now - confirmed).total_seconds() // 60)} min ago")
        hint = hints.get(f["id"])
        if hint and hint.available and hint.age_min is not None:
            if hint.age_min < w["hint_fresh_h"] * 60:
                score += w["fresh_hint_weight"]
                reasons.append("e-RaktKosh shows stock" + (" (live)" if hint.age_min == 0 else ", updated recently"))
            elif hint.age_min < w["hint_stale_h"] * 60:
                score += w["stale_hint_weight"]
                reasons.append("e-RaktKosh shows stock, updated today")
        if f.get("type") == "Blood Bank":
            score += w["blood_bank_weight"]
            reasons.append("blood bank")
        score -= w["distance_weight"] * f["distance_km"]
        reasons.append(f"{f['distance_km']:.1f} km away")
        ranked.append(Ranked(f["id"], round(score, 3), f["distance_km"], reasons))
    return sorted(ranked, key=lambda r: (-r.score, r.distance_km))


def build_batch(ranked: list[Ranked], by_id: dict[str, dict[str, Any]], n: int, places: Any) -> list[dict[str, Any]]:
    """The top n centres still open for business, checked fresh with Google Places. A centre
    Places cannot check is kept: Places is a freshness check, not the allow-list."""
    batch = []
    for entry in ranked:
        if len(batch) >= n:
            break
        facility = by_id[entry.facility_id]
        status, open_now, phone = None, None, ""
        if facility.get("place_id") and places is not None:
            try:
                contact = places.contact(facility["place_id"])
                status = contact.get("businessStatus")
                open_now = (contact.get("currentOpeningHours") or {}).get("openNow")
                phone = contact.get("internationalPhoneNumber") or ""
            except Exception:  # noqa: BLE001
                status = None
        if status == "CLOSED_PERMANENTLY":
            continue
        # The phone is Places' fresh number, kept only for this batch (Places terms); a real call
        # in a judged test dials it, else e-RaktKosh's number.
        batch.append({"facility": facility, "rank": entry, "business_status": status, "open_now": open_now,
                      "phone": phone})
    return batch
