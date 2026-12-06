"""Tests for the intake's code checks and geocoding (no model call)."""

from __future__ import annotations

from backend.intake import check, locate, schema


def test_known_codes_and_units_pass() -> None:
    r = check({"group": "O-", "component": "PRBC", "units": 2, "area_text": "Gachibowli", "urgency": "now",
               "language": "te", "transcript": "x", "missing": []})
    assert (r.group, r.component, r.units, r.missing) == ("O-", "PRBC", 2, [])


def test_unknown_or_empty_values_are_missing_whatever_the_model_says() -> None:
    r = check({"group": "O negative", "component": "red cells", "units": 0, "area_text": "", "urgency": "now",
               "language": "te", "transcript": "x", "missing": []})
    assert r.group is None and r.component is None and r.units is None
    assert r.missing == ["group", "component", "units", "area_text"]


class FakePlaces:
    def __init__(self, places):
        self.places = places

    def search(self, text):
        return self.places


def test_locate_keeps_places_in_the_region_only() -> None:
    base = {"group": "O-", "component": "PRBC", "units": 2, "urgency": "now", "language": "te", "transcript": "",
            "missing": []}
    near = locate(check({**base, "area_text": "Gachibowli"}),
                  FakePlaces([{"location": {"latitude": 17.44, "longitude": 78.35}, "displayName": {"text": "Gachibowli"}}]))
    assert near.lat == 17.44 and near.complete
    far = locate(check({**base, "area_text": "Mumbai"}),
                 FakePlaces([{"location": {"latitude": 19.07, "longitude": 72.88}}]))
    assert far.lat is None and "area_text" in far.missing and not far.complete


def test_schema_offers_only_known_codes() -> None:
    props = schema()["properties"]
    assert "O-" in props["group"]["enum"] and "PRBC" in props["component"]["enum"]


def test_the_area_name_is_the_locality_not_the_street_or_the_city() -> None:
    from backend.sources.places import pick_area
    results = [
        {"address_components": [{"long_name": "Indira Nagar", "types": ["sublocality_level_2", "sublocality"]},
                                {"long_name": "Gachibowli", "types": ["sublocality_level_1", "sublocality"]},
                                {"long_name": "Hyderabad", "types": ["locality"]}]},
    ]
    assert pick_area(results) == "Gachibowli"
    assert pick_area([{"address_components": [{"long_name": "Hyderabad", "types": ["locality"]}]}]) == "Hyderabad"
    assert pick_area([]) is None
