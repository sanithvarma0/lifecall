"""Parser tests on saved e-RaktKosh responses (fetched 4 Dec 2026; no network)."""

from __future__ import annotations

import base64
import json
from pathlib import Path

from backend.jobs.refresh import facility_doc, facility_id, normalise_phone
from backend.sources.eraktkosh import COMPONENT_CODES, GROUP_CODES, parse_directory, parse_stock, token

FIXTURES = Path(__file__).resolve().parents[2] / "data" / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_token_is_the_parameters_as_escaped_base64_json() -> None:
    encoded = token({"stateCode": 36, "districtCode": 902, "lang": 0})
    b64 = encoded.encode().decode("unicode_escape")
    assert json.loads(base64.b64decode(b64)) == [
        {"name": "stateCode", "value": "36"}, {"name": "districtCode", "value": "902"},
        {"name": "lang", "value": "0"}]


def test_directory_rows_carry_the_hospital_code_and_contacts() -> None:
    rows = parse_directory(load("erk_directory_902.json"), 902)
    assert len(rows) >= 70
    first = rows[0]
    assert first.erk_code.isdigit() and first.name and first.address
    assert all(r.district_code == 902 for r in rows)
    assert {r.type for r in rows} <= {"Blood Bank", "Blood Storage Unit"}
    assert len({r.erk_code for r in rows}) == len(rows)


def test_stock_rows_read_units_per_group_and_update_time() -> None:
    rows = parse_stock(load("erk_stock_902_Oneg_PRBC.json"))
    available = [r for r in rows if r.available]
    assert available and all(r.units_by_group.get("O-", 0) > 0 for r in available)
    # Every row has either an update time or the "live stock" badge.
    assert all(r.portal_updated_at is not None or r.live for r in rows)
    assert any(r.live for r in rows)
    assert any(not r.available and not r.units_by_group for r in rows)
    assert all("<" not in r.name and "<" not in r.address for r in rows)


def test_code_maps_cover_every_group_and_component() -> None:
    assert set(GROUP_CODES) == {"A+", "A-", "B+", "B-", "O+", "O-", "AB+", "AB-", "Oh+", "Oh-"}
    assert COMPONENT_CODES["PRBC"] == [12, 28]  # packed RBC and SAGM packed RBC


def test_placeholder_and_bad_phones_are_invalid() -> None:
    assert normalise_phone("9885642579") == ("+919885642579", True)
    assert normalise_phone("1234567890")[1] is False
    assert normalise_phone("-")[1] is False
    assert normalise_phone("")[1] is False


def test_new_facility_starts_ungeocoded_and_callable_and_refresh_keeps_our_fields() -> None:
    row = parse_directory(load("erk_directory_902.json"), 902)[0]
    new = facility_doc(row, is_new=True)
    assert facility_id(row.erk_code) == f"erk_{row.erk_code}"
    assert new["geo_status"] == "pending" and new["do_not_call"] is False and new["active"] is True
    again = facility_doc(row, is_new=False)
    assert "do_not_call" not in again and "place_id" not in again and "notes" not in again
