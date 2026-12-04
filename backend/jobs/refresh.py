"""The daily directory refresh: e-RaktKosh blood centres into Firestore `facilities`.

build/DATA_SOURCES.md, section 3. Runs at 06:00 IST inside the API process, and by
hand with `uv run python -m scripts.refresh_directory`. Geocoding (Google Places)
is a separate step, added once a Maps API key exists; until then new facilities
stay `geo_status: pending` and are left out of radius search.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import phonenumbers

from backend import store
from backend.sources.eraktkosh import DISTRICTS, DirectoryRow, ERaktKosh

# Numbers seen in e-RaktKosh that are placeholders, not phones.
JUNK_NUMBERS = {"1234567890", "0", "-", "0000000000"}
# A facility missing from this many daily refreshes in a row is marked inactive.
MISSES_BEFORE_INACTIVE = 2


def facility_id(erk_code: str) -> str:
    return f"erk_{erk_code}"


def normalise_phone(raw: str) -> tuple[str | None, bool]:
    """(E.164 number, valid). Indian numbers only; placeholders and bad lengths are invalid."""
    digits = "".join(ch for ch in raw if ch.isdigit() or ch == "+")
    if not digits or digits.lstrip("+0") == "" or digits in JUNK_NUMBERS:
        return None, False
    try:
        number = phonenumbers.parse(digits, "IN")
    except phonenumbers.NumberParseException:
        return None, False
    if not phonenumbers.is_valid_number(number):
        return None, False
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164), True


def facility_doc(row: DirectoryRow, *, is_new: bool) -> dict[str, Any]:
    """The fields e-RaktKosh owns. Fields owned by geocoding (place_id, lat, lng, ...) and by
    LifeCall (do_not_call, notes) are set only when the document is first created."""
    phone, valid = normalise_phone(row.phone)
    now = store.now()
    doc: dict[str, Any] = {
        "source": "eraktkosh", "erk_code": row.erk_code, "name": row.name, "address": row.address,
        "district_code": row.district_code, "district": DISTRICTS.get(row.district_code, ""),
        "category": row.category, "type": row.type, "erk_phone": phone, "erk_phone_raw": row.phone,
        "phone_valid": valid, "erk_email": row.email or None,
        "active": True, "missed_refreshes": 0, "last_seen_in_directory": now,
    }
    if is_new:
        doc |= {"first_seen": now, "place_id": None, "lat": None, "lng": None, "geohash": None,
                "latlng_fetched_at": None, "geo_status": "pending", "do_not_call": False, "notes": {}}
    return doc


@dataclass
class RefreshReport:
    district_code: int
    seen: int
    new: int
    went_missing: int
    invalid_phones: int


def refresh_district(source: ERaktKosh, district_code: int) -> RefreshReport:
    rows = source.directory(district_code)
    if not rows:
        # An empty answer is treated as an outage, never as "every centre closed".
        raise RuntimeError(f"e-RaktKosh returned no centres for district {district_code}")
    existing = store.facility_ids(district_code)
    seen = {facility_id(r.erk_code) for r in rows}
    docs = [(facility_id(r.erk_code), facility_doc(r, is_new=facility_id(r.erk_code) not in existing)) for r in rows]

    missing = []
    for fid in existing - seen:
        current = store.get_facility(fid) or {}
        misses = int(current.get("missed_refreshes", 0)) + 1
        missing.append((fid, {"missed_refreshes": misses, "active": misses < MISSES_BEFORE_INACTIVE}))
    store.upsert_facilities([*docs, *missing])
    return RefreshReport(district_code=district_code, seen=len(seen), new=len(seen - existing),
                         went_missing=len(missing), invalid_phones=sum(not d["phone_valid"] for _, d in docs))


def refresh_all(districts: list[int] | None = None) -> list[RefreshReport]:
    source = ERaktKosh()
    return [refresh_district(source, d) for d in (districts or list(DISTRICTS))]


# --- geocoding (Google Places) -------------------------------------------------

REGEOCODE_DAYS = 25  # Google allows caching coordinates for at most 30 days


def needs_geocoding(facility: dict[str, Any], now: Any) -> bool:
    if facility.get("geo_status") in (None, "pending"):
        return True
    fetched = facility.get("latlng_fetched_at")
    return fetched is None or (now - fetched).days >= REGEOCODE_DAYS


def geocode_facilities(places: Any, *, limit: int | None = None) -> dict[str, int]:
    """Geocode active facilities that are new or whose coordinates are 25+ days old.
    Stores only place_id, lat, lng and our own match score (Google's terms)."""
    from backend.sources.places import geohash

    now = store.now()
    todo = [f for f in store.list_facilities() if needs_geocoding(f, now)][:limit]
    counts: dict[str, int] = {"matched": 0, "matched_weak": 0, "unmatched": 0}
    updates = []
    for facility in todo:
        match = places.geocode(facility["name"], facility["address"])
        counts[match.status] += 1
        update: dict[str, Any] = {"geo_status": match.status, "geo_score": match.score, "latlng_fetched_at": now}
        if match.status == "unmatched":
            update |= {"place_id": None, "lat": None, "lng": None, "geohash": None}
        else:
            update |= {"place_id": match.place_id, "lat": match.lat, "lng": match.lng,
                       "geohash": geohash(match.lat, match.lng)}
        updates.append((facility["id"], update))
    store.upsert_facilities(updates)
    return counts
