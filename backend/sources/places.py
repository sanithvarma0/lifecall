"""Google Places API (New): where each blood centre is, and how to reach it now.

build/DATA_SOURCES.md, section 2.3.

  geocode   Text Search on the e-RaktKosh name and address (once per facility, and again
            every 25 days); keeps only place_id, lat and lng
  contact   Place Details when a call batch is built: phone, opening hours, business
            status; used for that batch and never stored
  area_name Geocoding API reverse lookup: the locality a requester's device location is in
            ("Gachibowli"), shown back to them; not stored apart from the request's area text

Google's terms: place IDs may be kept indefinitely; coordinates for at most 30 days;
names, addresses, phones and hours from Google are not stored. The name and address
LifeCall stores come from e-RaktKosh.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import httpx
from rapidfuzz import fuzz

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"
GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"
SEARCH_FIELDS = "places.id,places.displayName,places.formattedAddress,places.location"
CONTACT_FIELDS = "nationalPhoneNumber,internationalPhoneNumber,currentOpeningHours,businessStatus"

HYDERABAD = (17.385, 78.4867)
SEARCH_RADIUS_M = 50_000
MATCH_STRONG = 80  # name similarity (0-100) for a confident match
MATCH_WEAK = 60    # below this, the facility stays unmatched and out of radius search
MAX_KM_FROM_CITY = 60

# Words that say what kind of place it is, not which one. Comparing names without them
# keeps "X Blood Centre" vs "X Hospital Blood Bank" from looking more different than it is.
_GENERIC = {"blood", "bank", "centre", "center", "hospital", "hospitals", "the", "and", "of", "unit", "a",
            "limited", "ltd", "pvt", "private", "voluntary", "storage", "society", "trust"}


@dataclass
class GeoMatch:
    place_id: str | None
    lat: float | None
    lng: float | None
    score: int
    status: str  # matched | matched_weak | unmatched


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def _core(name: str) -> str:
    words = [w for w in "".join(c if c.isalnum() else " " for c in name.casefold()).split() if w not in _GENERIC]
    return " ".join(words) or name.casefold()


def name_score(ours: str, theirs: str) -> int:
    """Similarity of two facility names, 0-100, ignoring generic words."""
    return int(max(fuzz.token_set_ratio(_core(ours), _core(theirs)), fuzz.token_set_ratio(ours, theirs) - 10))


# The most useful name for "where you are", best first: Gachibowli rather than Indira Nagar
# (too small) or Hyderabad (too big).
_AREA_TYPES = ("sublocality_level_1", "neighborhood", "sublocality_level_2", "locality")


def pick_area(results: list[dict[str, Any]]) -> str | None:
    """The locality name from a Geocoding reverse lookup's results, or None."""
    for wanted in _AREA_TYPES:
        for result in results:
            for part in result.get("address_components", []):
                if wanted in part.get("types", []):
                    return part.get("long_name") or None
    return None


def pick_match(name: str, places: list[dict[str, Any]]) -> GeoMatch:
    """Choose the best search result for a facility, or none."""
    best: GeoMatch = GeoMatch(None, None, None, 0, "unmatched")
    for place in places:
        location = place.get("location") or {}
        lat, lng = location.get("latitude"), location.get("longitude")
        if lat is None or lng is None or haversine_km(HYDERABAD, (lat, lng)) > MAX_KM_FROM_CITY:
            continue
        score = name_score(name, (place.get("displayName") or {}).get("text", ""))
        if score > best.score:
            best = GeoMatch(place.get("id"), lat, lng, score, "unmatched")
    if best.score >= MATCH_STRONG:
        best.status = "matched"
    elif best.score >= MATCH_WEAK:
        best.status = "matched_weak"
    else:
        best = GeoMatch(None, None, None, best.score, "unmatched")
    return best


class Places:
    def __init__(self, api_key: str, timeout_s: float = 15.0):
        if not api_key:
            raise ValueError("GOOGLE_MAPS_API_KEY is not set")
        self._key = api_key
        self._http = httpx.Client(timeout=timeout_s, headers={"X-Goog-Api-Key": api_key})

    def search(self, text: str) -> list[dict[str, Any]]:
        body = {"textQuery": text, "pageSize": 3, "regionCode": "IN",
                "locationBias": {"circle": {"center": {"latitude": HYDERABAD[0], "longitude": HYDERABAD[1]},
                                            "radius": SEARCH_RADIUS_M}}}
        response = self._http.post(SEARCH_URL, json=body, headers={"X-Goog-FieldMask": SEARCH_FIELDS})
        response.raise_for_status()
        return response.json().get("places", [])

    def geocode(self, name: str, address: str) -> GeoMatch:
        match = pick_match(name, self.search(f"{name}, {address}"))
        if match.status == "unmatched":
            # Long e-RaktKosh addresses sometimes confuse the search; try the name and city alone.
            match = max(match, pick_match(name, self.search(f"{name}, Hyderabad")), key=lambda m: m.score)
        return match

    def area_name(self, lat: float, lng: float) -> str | None:
        """The locality a point is in ("Gachibowli"), or None when Google has no name for it."""
        response = self._http.get(GEOCODE_URL, params={
            "latlng": f"{lat},{lng}", "key": self._key, "result_type": "|".join(_AREA_TYPES)})
        # Not raise_for_status: its message carries the URL, and this URL carries the key.
        if response.status_code != 200:
            raise RuntimeError(f"geocoding: HTTP {response.status_code}")
        body = response.json()
        if body.get("status") not in ("OK", "ZERO_RESULTS"):
            raise RuntimeError(f"geocoding: {body.get('status')}")
        return pick_area(body.get("results", []))

    def contact(self, place_id: str) -> dict[str, Any]:
        """Fetched fresh for a call batch; the caller must not store it."""
        response = self._http.get(DETAILS_URL.format(place_id=place_id), headers={"X-Goog-FieldMask": CONTACT_FIELDS})
        response.raise_for_status()
        return response.json()


# --- geohash (for Firestore geo queries later; LLD section 4) -----------------

_BASE32 = "0123456789bcdefghjkmnpqrstuvwxyz"


def geohash(lat: float, lng: float, precision: int = 9) -> str:
    lat_range, lng_range = [-90.0, 90.0], [-180.0, 180.0]
    bits, bit, chars, even = 0, 0, [], True
    while len(chars) < precision:
        rng, value = (lng_range, lng) if even else (lat_range, lat)
        mid = (rng[0] + rng[1]) / 2
        if value >= mid:
            bits, rng[0] = bits * 2 + 1, mid
        else:
            bits, rng[1] = bits * 2, mid
        even, bit = not even, bit + 1
        if bit == 5:
            chars.append(_BASE32[bits])
            bits, bit = 0, 0
    return "".join(chars)
