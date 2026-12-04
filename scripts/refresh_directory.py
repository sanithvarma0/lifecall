"""Refresh the blood-centre directory from e-RaktKosh into Firestore, by hand.

    uv run python -m scripts.refresh_directory                 # all three districts
    uv run python -m scripts.refresh_directory --district 902
    uv run python -m scripts.refresh_directory --geocode       # then geocode new / 25-day-old ones
    uv run python -m scripts.refresh_directory --geocode-only --limit 5
"""

from __future__ import annotations

import argparse
import sys

from backend.jobs.refresh import geocode_facilities, refresh_all
from backend.settings import get_settings
from backend.sources.places import Places


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--district", type=int, action="append", help="District code (902, 908, 920)")
    parser.add_argument("--geocode", action="store_true", help="Geocode with Google Places after the refresh")
    parser.add_argument("--geocode-only", action="store_true", help="Skip the e-RaktKosh refresh")
    parser.add_argument("--limit", type=int, default=None, help="Geocode at most this many")
    args = parser.parse_args()
    if not args.geocode_only:
        for report in refresh_all(args.district):
            print(f"district {report.district_code}: {report.seen} centres, {report.new} new, "
                  f"{report.went_missing} missing this time, {report.invalid_phones} without a valid phone")
    if args.geocode or args.geocode_only:
        places = Places(get_settings().secrets.google_maps_api_key)
        counts = geocode_facilities(places, limit=args.limit)
        print("geocoded: " + ", ".join(f"{k} {v}" for k, v in counts.items()))


if __name__ == "__main__":
    main()
