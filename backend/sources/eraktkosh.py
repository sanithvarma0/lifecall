"""e-RaktKosh (MoHFW, built by C-DAC): the blood-centre directory and live stock.

build/DATA_SOURCES.md, sections 2.1 and 2.2. e-RaktKosh has no documented API; these
are the JSON calls its own public pages make. All parsing lives in this file, so a
change on the site breaks only this file. Polite use: at most one request per second,
a user agent that names the project, the directory fetched once a day, and stock
cached by the caller.

Fetching needs the network; parsing (`parse_directory`, `parse_stock`) does not, and is
tested on saved responses in data/fixtures/.
"""

from __future__ import annotations

import base64
import html
import json
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx

BASE = "https://eraktkosh.mohfw.gov.in/BLDAHIMS/bloodbank/nearbyBB.cnt"
USER_AGENT = "LifeCall-prototype/0.1 (Build with Gemini hackathon; low-rate research use)"
TELANGANA = 36
DISTRICTS = {902: "Hyderabad", 908: "Rangareddy", 920: "Medchal-Malkajgiri"}

# e-RaktKosh codes, from the site's own drop-downs (checked 4 Dec 2026).
GROUP_CODES = {"A+": 11, "A-": 12, "B+": 13, "B-": 14, "O+": 15, "O-": 16, "AB+": 17, "AB-": 18,
               "Oh+": 22, "Oh-": 23}
# How the stock text names each group ("O-Ve:4").
GROUP_LABELS = {"A+": "A+Ve", "A-": "A-Ve", "B+": "B+Ve", "B-": "B-Ve", "O+": "O+Ve", "O-": "O-Ve",
                "AB+": "AB+Ve", "AB-": "AB-Ve", "Oh+": "Oh+VE", "Oh-": "Oh-VE"}
# One LifeCall component can be stored under several e-RaktKosh components; query all and merge.
COMPONENT_CODES = {"PRBC": [12, 28], "whole_blood": [11], "platelets_sdp": [14], "platelets_rdp": [23, 20],
                   "ffp": [13, 19], "cryo": [17]}

_HOSPITAL_CODE = re.compile(r"hospitalCode=(\d+)")
_TAG = re.compile(r"<[^>]+>")
_GROUP_UNITS = re.compile(r"([ABO]{1,2}h?[+-]V[eE])\s*:\s*(\d+)")
_PHONE = re.compile(r"Phone:\s*([^,]*)")
_EMAIL = re.compile(r"Email:\s*([^\s,]*)")


def token(params: dict[str, Any]) -> str:
    """The `abfhttf` parameter: the same parameters as JSON, base64-encoded, with each
    character written as a \\uXXXX escape. It is how the page encodes its parameters,
    not a login or a captcha."""
    pairs = [{"name": k, "value": str(v)} for k, v in params.items()]
    encoded = base64.b64encode(json.dumps(pairs, separators=(",", ":")).encode()).decode()
    return "".join(f"\\u{ord(c):04x}" for c in encoded)


@dataclass
class DirectoryRow:
    erk_code: str
    name: str
    address: str
    phone: str
    email: str
    category: str
    type: str
    district_code: int


@dataclass
class StockRow:
    name: str
    address: str
    phone: str
    category: str
    available: bool
    units_by_group: dict[str, int] = field(default_factory=dict)
    portal_updated_at: datetime | None = None
    type: str = ""
    # The centre's stock system is connected to e-RaktKosh in real time: the site shows a
    # "live stock" badge instead of an update time (seen on 4 Dec 2026).
    live: bool = False


def _text(value: Any) -> str:
    return html.unescape(_TAG.sub(" ", str(value or ""))).replace("​", "").strip(" ,")


def _clean(value: str) -> str:
    value = re.sub(r"\s+", " ", value)
    return re.sub(r"\s*,(\s*,)+", ",", value).strip(" ,")


def parse_directory(data: dict[str, Any], district_code: int) -> list[DirectoryRow]:
    """Rows: [sno, name, address, phone, email, category, "-", links_html, type]."""
    rows = []
    for row in data.get("data") or []:
        if len(row) < 9:
            continue
        match = _HOSPITAL_CODE.search(str(row[7]))
        if not match:
            continue
        rows.append(DirectoryRow(
            erk_code=match.group(1), name=_clean(_text(row[1])), address=_clean(_text(row[2])),
            phone=_clean(_text(row[3])), email=_clean(_text(row[4])), category=_clean(_text(row[5])),
            type=normalise_type(_text(row[8])), district_code=district_code))
    return rows


def parse_stock(data: dict[str, Any]) -> list[StockRow]:
    """Rows: [sno, "name<br/>address<br/>Phone: ...", category, availability_html, "YYYY-MM-DD HH:MM:SS", type].
    Stock rows carry no hospital code; the caller matches them to the directory by name."""
    rows = []
    for row in data.get("data") or []:
        if len(row) < 6:
            continue
        pieces = [_clean(html.unescape(_TAG.sub("", p))) for p in str(row[1]).split("<br/>")]
        name = pieces[0] if pieces else ""
        address = pieces[1] if len(pieces) > 1 else ""
        contact = " ".join(pieces[2:])
        phone = _PHONE.search(contact)
        availability = _text(row[3])
        units = {_group_from_label(label): int(n) for label, n in _GROUP_UNITS.findall(availability)}
        live = "live_stock" in str(row[4])
        try:
            updated = datetime.strptime(str(row[4]).strip(), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            updated = None
        rows.append(StockRow(
            name=name, address=address, phone=_clean(phone.group(1)) if phone else "",
            category=_clean(_text(row[2])).replace("null", ""),
            available=availability.lower().startswith("available") and bool(units),
            units_by_group=units, portal_updated_at=updated, type=normalise_type(_text(row[5])), live=live))
    return rows


def normalise_type(value: str) -> str:
    value = _clean(value)
    return "Blood Storage Unit" if value.upper() == "BSU" else value


def _group_from_label(label: str) -> str:
    for group, known in GROUP_LABELS.items():
        if known.lower() == label.lower():
            return group
    return label


class ERaktKosh:
    """The two calls, with a minimum interval between requests."""

    def __init__(self, min_interval_s: float = 1.0, timeout_s: float = 20.0):
        self.min_interval_s = min_interval_s
        self._last = 0.0
        self._lock = threading.Lock()
        self._http = httpx.Client(timeout=timeout_s, headers={"User-Agent": USER_AGENT,
                                                              "X-Requested-With": "XMLHttpRequest"})

    def _get(self, hmode: str, params: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            wait = self.min_interval_s - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
        response = self._http.get(BASE, params={"hmode": hmode, **params, "abfhttf": token(params)})
        response.raise_for_status()
        return json.loads(response.content.decode("utf-8", "replace"))

    def directory_raw(self, district_code: int, state: int = TELANGANA) -> dict[str, Any]:
        return self._get("GETNEARBYBLOODBANK", {"stateCode": state, "districtCode": district_code, "lang": 0})

    def stock_raw(self, district_code: int, group_code: int, component_code: int,
                  state: int = TELANGANA) -> dict[str, Any]:
        return self._get("GETNEARBYSTOCKDETAILS", {"stateCode": state, "districtCode": district_code,
                                                   "bloodGroup": group_code, "bloodComponent": component_code,
                                                   "lang": 0})

    def directory(self, district_code: int) -> list[DirectoryRow]:
        return parse_directory(self.directory_raw(district_code), district_code)

    def stock(self, district_code: int, group: str, component: str) -> list[StockRow]:
        """Stock for one LifeCall group and component, merged over its e-RaktKosh components
        (PRBC is stored as two). A centre listed twice keeps its higher count."""
        merged: dict[str, StockRow] = {}
        for code in COMPONENT_CODES[component]:
            for row in parse_stock(self.stock_raw(district_code, GROUP_CODES[group], code)):
                key = row.name.casefold()
                old = merged.get(key)
                if old is None or row.units_by_group.get(group, 0) > old.units_by_group.get(group, 0):
                    merged[key] = row
        return list(merged.values())
