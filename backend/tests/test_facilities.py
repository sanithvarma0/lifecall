"""Tests for finding and ranking centres (LLD section 7). Made-up facilities; no network."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from backend.facilities import Hint, build_batch, find, match_hints, rank
from backend.settings import get_settings
from backend.sources.eraktkosh import StockRow

NOW = datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc)
GACHIBOWLI = (17.4401, 78.3489)


def facility(fid, lat, lng, **kw):
    return {"id": fid, "name": kw.pop("name", f"Centre {fid}"), "active": True, "do_not_call": False,
            "phone_valid": True, "geo_status": "matched", "lat": lat, "lng": lng, "district_code": 908,
            "type": "Blood Bank", "source": "eraktkosh", "place_id": f"p_{fid}", **kw}


NEAR = facility("near", 17.4410, 78.3500)          # about 0.15 km
MID = facility("mid", 17.4600, 78.3600)            # about 2.5 km
FAR = facility("far", 17.5000, 78.4500)            # about 12 km


def test_find_keeps_dialable_geocoded_centres_within_the_radius_nearest_first() -> None:
    skipped = [facility("off", 17.441, 78.35, active=False), facility("dnc", 17.441, 78.35, do_not_call=True),
               facility("nophone", 17.441, 78.35, phone_valid=False),
               facility("nogeo", 17.441, 78.35, geo_status="unmatched")]
    found = find([FAR, MID, NEAR, *skipped], *GACHIBOWLI, radius_km=5)
    assert [f["id"] for f in found] == ["near", "mid"]
    assert found[0]["distance_km"] < found[1]["distance_km"] < 5


def test_hints_match_stock_rows_by_name_and_age() -> None:
    rows = {908: [StockRow(name="Omega Hospital Blood Centre", address="", phone="", category="", available=True,
                           units_by_group={"O-": 3}, live=True),
                  StockRow(name="Yashoda Hospital Blood Bank", address="", phone="", category="", available=True,
                           units_by_group={"O-": 0}, portal_updated_at=NOW - timedelta(hours=2))]}
    omega = facility("omega", 17.44, 78.35, name="Omega Hospital Blood Centre")
    yashoda = facility("yashoda", 17.44, 78.35, name="Yashoda Hospitals Blood Bank")
    other = facility("other", 17.44, 78.35, name="Completely Different Name")
    hints = match_hints([omega, yashoda, other], rows, "O-", NOW, min_score=80)
    assert hints["omega"].available and hints["omega"].units == 3 and hints["omega"].age_min == 0
    assert not hints["yashoda"].available and round(hints["yashoda"].age_min) == 120
    assert "other" not in hints


def test_rank_follows_the_lld_formula() -> None:
    near, mid = find([NEAR, MID], *GACHIBOWLI, radius_km=5)
    hints = {"mid": Hint(available=True, units=2, age_min=30, portal_name="x")}
    ranked = rank([near, mid], hints, confirmed_at={}, said_no_at={}, settings=get_settings(), now=NOW)
    # mid: +1.5 fresh hint + 1 blood bank - 0.3 * 2.5 km beats near: + 1 - 0.3 * 0.15 km
    assert [r.facility_id for r in ranked] == ["mid", "near"]
    assert any("e-RaktKosh shows stock" in reason for reason in ranked[0].reasons)


def test_our_own_fresh_confirmation_outranks_a_portal_hint() -> None:
    near, mid = find([NEAR, MID], *GACHIBOWLI, radius_km=5)
    hints = {"mid": Hint(available=True, units=2, age_min=30, portal_name="x")}
    ranked = rank([near, mid], hints, confirmed_at={"near": NOW - timedelta(minutes=20)}, said_no_at={},
                  settings=get_settings(), now=NOW)
    assert ranked[0].facility_id == "near" and "we confirmed it 20 min ago" in ranked[0].reasons


def test_a_centre_that_just_said_no_is_left_out() -> None:
    near, mid = find([NEAR, MID], *GACHIBOWLI, radius_km=5)
    ranked = rank([near, mid], {}, confirmed_at={}, said_no_at={"near": NOW - timedelta(minutes=10)},
                  settings=get_settings(), now=NOW)
    assert [r.facility_id for r in ranked] == ["mid"]
    later = rank([near, mid], {}, confirmed_at={}, said_no_at={"near": NOW - timedelta(minutes=45)},
                 settings=get_settings(), now=NOW)
    assert len(later) == 2


class FakePlaces:
    def __init__(self, statuses):
        self.statuses = statuses

    def contact(self, place_id):
        status = self.statuses.get(place_id)
        if status == "error":
            raise RuntimeError("network")
        return {"businessStatus": status, "currentOpeningHours": {"openNow": True}}


def test_build_batch_skips_permanently_closed_and_keeps_unchecked() -> None:
    found = find([NEAR, MID, FAR], *GACHIBOWLI, radius_km=20)
    ranked = rank(found, {}, confirmed_at={}, said_no_at={}, settings=get_settings(), now=NOW)
    by_id = {f["id"]: f for f in found}
    places = FakePlaces({"p_near": "CLOSED_PERMANENTLY", "p_mid": "OPERATIONAL", "p_far": "error"})
    batch = build_batch(ranked, by_id, 2, places)
    assert [b["facility"]["id"] for b in batch] == ["mid", "far"]
    assert batch[0]["open_now"] is True and batch[1]["business_status"] is None


def test_ranking_history_counts_real_calls_only() -> None:
    """5 Dec: a simulated "available" ranked Medicover first in the next real batch."""
    from backend.facilities import history

    at = NOW - timedelta(minutes=10)
    calls = [
        {"facility_id": "a", "mode": "simulated", "group": "O-", "component": "PRBC", "verified_outcome": "available",
         "updated_at": at},
        {"facility_id": "b", "mode": "real", "group": "O-", "component": "PRBC", "verified_outcome": "available",
         "updated_at": at},
        {"facility_id": "c", "mode": "real", "group": "O-", "component": "PRBC", "verified_outcome": "not_available",
         "updated_at": at},
        {"facility_id": "d", "mode": "real", "group": "B+", "component": "PRBC", "verified_outcome": "available",
         "updated_at": at},
    ]
    confirmed, said_no = history(calls, "O-", "PRBC")
    assert confirmed == {"b": at} and said_no == {"c": at}