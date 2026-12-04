"""Print geocoding results and the facilities near a point.

    uv run python -m scripts.geo_report --near 17.4401 78.3489
"""

from __future__ import annotations

import argparse
import collections
import sys

from backend import store
from backend.sources.places import haversine_km


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--near", type=float, nargs=2, default=(17.4401, 78.3489), help="lat lng (default Gachibowli)")
    parser.add_argument("--km", type=float, default=5.0)
    args = parser.parse_args()

    facilities = store.list_facilities()
    print(dict(collections.Counter(f.get("geo_status") for f in facilities)))
    print("--- unmatched (left out of radius search)")
    for f in facilities:
        if f.get("geo_status") == "unmatched":
            print(f"  {f['name']} | {f['district']} | best score {f.get('geo_score')}")
    print("--- weak matches (location from a less certain name match)")
    for f in sorted((f for f in facilities if f.get("geo_status") == "matched_weak"), key=lambda f: f["geo_score"]):
        print(f"  {f['geo_score']:3} {f['name']} | {f['district']}")
    point = tuple(args.near)
    near = sorted((haversine_km(point, (f["lat"], f["lng"])), f["name"], f["geo_status"])
                  for f in facilities if f.get("lat") is not None)
    inside = [n for n in near if n[0] <= args.km]
    print(f"--- within {args.km:g} km of {point}: {len(inside)}")
    for distance, name, status in near[:10]:
        print(f"  {distance:4.1f} km  {name}  ({status})")


if __name__ == "__main__":
    main()
