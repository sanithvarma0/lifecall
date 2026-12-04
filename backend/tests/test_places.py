"""No-network tests for geocoding matches, distances and geohash."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from backend.jobs.refresh import needs_geocoding
from backend.sources.places import geohash, haversine_km, name_score, pick_match


def place(name: str, lat: float = 17.40, lng: float = 78.47, pid: str = "p1") -> dict:
    return {"id": pid, "displayName": {"text": name}, "location": {"latitude": lat, "longitude": lng}}


def test_names_match_despite_generic_words() -> None:
    assert name_score("Aditya Blood Centre", "Aditya Blood Bank") >= 80
    assert name_score("Jagruthi Blood Centre", "Apollo Hospitals") < 60


def test_best_named_result_in_the_city_wins() -> None:
    match = pick_match("Aditya Blood Centre", [place("Apollo Hospitals", pid="a"),
                                               place("Aditya Blood Bank", pid="b")])
    assert match.status == "matched" and match.place_id == "b"


def test_results_far_from_the_city_are_ignored() -> None:
    match = pick_match("Aditya Blood Centre", [place("Aditya Blood Centre", lat=12.97, lng=77.59)])  # Bengaluru
    assert match.status == "unmatched" and match.lat is None


def test_a_poor_match_leaves_the_facility_unmatched() -> None:
    assert pick_match("Rudhira Voluntary Blood Centre", [place("City Pharmacy")]).status == "unmatched"


def test_distance_and_geohash() -> None:
    assert 7 < haversine_km((17.385, 78.4867), (17.44, 78.44)) < 9
    assert geohash(17.385, 78.4867).startswith("tepf")
    assert len(geohash(17.385, 78.4867)) == 9


def test_coordinates_are_refreshed_before_googles_30_day_limit() -> None:
    now = datetime(2026, 12, 4, tzinfo=timezone.utc)
    assert needs_geocoding({"geo_status": "pending"}, now)
    assert not needs_geocoding({"geo_status": "matched", "latlng_fetched_at": now - timedelta(days=3)}, now)
    assert needs_geocoding({"geo_status": "matched", "latlng_fetched_at": now - timedelta(days=25)}, now)
