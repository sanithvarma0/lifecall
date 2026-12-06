"""Tests for the API and the event stream: in-memory events, fake storage, no network."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from backend import api as api_module
from backend.events import EventBus, MemoryEvents
from backend.main import create_app
from backend.settings import get_settings

TOKEN = "test-internal-token"


@pytest.fixture
def fake_store(monkeypatch):
    requests, calls, audits = {}, [], []
    monkeypatch.setattr(api_module.store, "create_request",
                        lambda data: requests.setdefault("r_1", {**data, "id": "r_1"})["id"])
    monkeypatch.setattr(api_module.store, "get_request", lambda rid: requests.get(rid))
    monkeypatch.setattr(api_module.store, "list_calls", lambda rid: [c for c in calls if c["request_id"] == rid])
    monkeypatch.setattr(api_module.store, "audit", audits.append)
    return requests, calls, audits


def make_app(pin: str = "", started: list | None = None):
    base = get_settings()
    settings = base.model_copy(update={
        "test_mode": True, "test_mode_pin": pin,
        "secrets": base.secrets.model_copy(update={"internal_api_token": TOKEN})})
    started = started if started is not None else []
    app = create_app(settings, event_store=MemoryEvents(),
                     start_run=lambda app, rid, need, body: started.append((rid, need)))
    return app, started


def test_the_bus_replays_after_a_sequence_number_then_sends_heartbeats() -> None:
    bus = EventBus(MemoryEvents())
    for i in range(3):
        bus.publish("r_1", "agent.step", {"i": i})

    async def collect():
        got = []
        async for event in bus.stream("r_1", after_seq=1, heartbeat_seconds=0.05):
            got.append(None if event is None else event.seq)
            if len(got) == 3:
                break
        return got

    assert asyncio.run(collect()) == [2, 3, None]


def test_unknown_event_types_are_refused() -> None:
    with pytest.raises(ValueError):
        EventBus(MemoryEvents()).publish("r_1", "made.up", {})


def test_workers_post_lines_and_facts_with_the_token_only(fake_store) -> None:
    app, _ = make_app()
    client = TestClient(app)
    body = {"request_id": "r_1", "call_id": "c_1", "type": "call.line", "payload": {"text": "hello"}}
    assert client.post("/internal/events", json=body).status_code == 401
    ok = client.post("/internal/events", json=body, headers={"x-internal-token": TOKEN})
    assert ok.status_code == 201 and ok.json()["seq"] == 1
    other = client.post("/internal/events", json={**body, "type": "agent.step"}, headers={"x-internal-token": TOKEN})
    assert other.status_code == 422


def test_a_confirmed_request_is_stored_announced_and_handed_to_the_agent(fake_store) -> None:
    requests, _, _ = fake_store
    app, started = make_app()
    client = TestClient(app)
    body = {"group": "O-", "component": "PRBC", "units": 2, "area_text": "Gachibowli", "lat": 17.44, "lng": 78.35}
    response = client.post("/api/requests", json=body)
    assert response.status_code == 201 and response.json() == {"request_id": "r_1"}
    assert started == [("r_1", {"group": "O-", "component": "PRBC", "units": 2})]
    assert requests["r_1"]["status"] == "confirmed"
    assert client.post("/api/requests", json={**body, "group": "O negative"}).status_code == 422


def test_the_snapshot_and_its_404(fake_store) -> None:
    requests, calls, _ = fake_store
    requests["r_9"] = {"id": "r_9", "status": "calling"}
    calls.append({"id": "c_1", "request_id": "r_9", "status": "in_progress"})
    client = TestClient(make_app()[0])
    snap = client.get("/api/requests/r_9").json()
    assert snap["request"]["status"] == "calling" and [c["id"] for c in snap["calls"]] == ["c_1"]
    assert client.get("/api/requests/nope").status_code == 404


def test_the_event_stream_replays_what_happened(fake_store) -> None:
    app, _ = make_app()
    bus = app.state.bus
    bus.publish("r_1", "request.updated", {"status": "confirmed"})
    bus.publish("r_1", "agent.step", {"tool": "find_facilities"})
    client = TestClient(app)
    with client.stream("GET", "/api/requests/r_1/events?after=1") as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        lines = []
        for line in response.iter_lines():
            lines.append(line)
            if line.startswith("data:"):
                break
    assert "id: 2" in lines and "event: agent.step" in lines


def test_the_test_mode_switch_is_locked_without_a_pin_and_needs_the_right_one(fake_store) -> None:
    _, _, audits = fake_store
    locked = TestClient(make_app(pin="")[0])
    assert locked.get("/api/mode").json() == {"test_mode": True, "switch_locked": True}
    assert locked.post("/api/mode", json={"test_mode": False, "pin": "x"}).status_code == 403
    app, _ = make_app(pin="4321")
    client = TestClient(app)
    assert client.post("/api/mode", json={"test_mode": False, "pin": "0000"}).status_code == 403
    assert client.post("/api/mode", json={"test_mode": False, "pin": "4321"}).json() == {"test_mode": False}
    assert [a["allowed"] for a in audits] == [False, True]


def test_safeguards_reports_the_live_rules_and_an_audit_without_phone_numbers(fake_store, monkeypatch) -> None:
    facilities = [{"id": "f1", "name": "Omega", "source": "eraktkosh", "active": True},
                  {"id": "f2", "name": "Asked not to call", "source": "eraktkosh", "active": True, "do_not_call": True}]
    monkeypatch.setattr(api_module.store, "list_facilities", lambda: facilities)
    monkeypatch.setattr(api_module.store, "recent_audit", lambda limit: [
        {"action": "can_dial", "allowed": True, "facility_id": "f1", "mode": "simulated", "reason": "",
         "dial_to_masked": "+9190000****", "request_id": "r_1"}])
    app, _ = make_app()
    body = TestClient(app).get("/api/safeguards").json()
    settings = get_settings()
    assert body["test_mode"] is True
    assert body["real_calls"] == settings.raw["batch"]["real_calls"]
    assert body["allow_list"] == 1                        # do-not-call is not callable
    assert body["keep_days"]["calls"] == 7
    assert body["call_log_files_days"] == 7
    assert body["audit"] == [{"action": "can_dial", "allowed": True, "mode": "simulated", "reason": "",
                              "facility": "Omega", "at": ""}]   # no number, masked or not


def test_the_call_log_expiry_matches_the_config() -> None:
    from pathlib import Path

    conf = (Path(__file__).resolve().parents[2] / "deploy" / "lifecall-tmpfiles.conf").read_text(encoding="utf-8")
    rule = next(line for line in conf.splitlines() if line.startswith("e "))
    assert rule.split()[-1] == f"{get_settings().raw['retention']['call_log_files_days']}d"


class FakePlaces:
    """Places without the network: one Gachibowli result, and an area name for any point."""

    def __init__(self, *_):
        self.named = []

    def search(self, text):
        if "nowhere" in text:
            return [{"location": {"latitude": 19.07, "longitude": 72.88}, "displayName": {"text": "Mumbai"}}]
        return [{"location": {"latitude": 17.4401, "longitude": 78.3489}, "displayName": {"text": "Gachibowli"}}]

    def area_name(self, lat, lng):
        FakePlaces.last = (lat, lng)
        return "Gachibowli"


def test_locate_rounds_a_device_location_and_names_it_only_inside_the_region(monkeypatch) -> None:
    monkeypatch.setattr(api_module, "Places", FakePlaces)
    client = TestClient(make_app()[0])
    near = client.get("/api/locate", params={"lat": 17.440123, "lng": 78.348977}).json()
    assert near == {"lat": 17.44, "lng": 78.349, "place_name": "Gachibowli", "inside": True,
                    "km_from_city": near["km_from_city"]}
    assert FakePlaces.last == (17.44, 78.349)  # Google gets the rounded point, not the exact one
    FakePlaces.last = None
    far = client.get("/api/locate", params={"lat": 12.9716, "lng": 77.5946}).json()
    assert far["inside"] is False and far["place_name"] is None and far["km_from_city"] > 400
    assert FakePlaces.last is None  # a point outside the region is not sent on


def test_locate_finds_a_typed_area_in_the_region_only(monkeypatch) -> None:
    monkeypatch.setattr(api_module, "Places", FakePlaces)
    client = TestClient(make_app()[0])
    found = client.get("/api/locate", params={"q": "Gachibowli"}).json()
    assert found["place_name"] == "Gachibowli" and found["inside"] is True
    assert client.get("/api/locate", params={"q": "nowhere"}).status_code == 404
    assert client.get("/api/locate").status_code == 422


class FakeLiveKit:
    """LiveKit's server API without the network: records rooms and dispatches."""

    rooms: list = []
    dispatches: list = []

    def __init__(self, *_):
        self.room = self
        self.agent_dispatch = self

    async def list_rooms(self, _):
        return type("R", (), {"rooms": [type("Room", (), {"name": n})() for n in FakeLiveKit.rooms]})()

    async def create_room(self, req):
        FakeLiveKit.rooms.append(req.name)

    async def create_dispatch(self, req):
        FakeLiveKit.dispatches.append((req.agent_name, req.room, req.metadata))

    async def aclose(self):
        pass


def test_an_intake_opens_a_room_with_the_intake_agent_and_caps_how_many_run(monkeypatch) -> None:
    monkeypatch.setattr(api_module.lkapi, "LiveKitAPI", FakeLiveKit)
    FakeLiveKit.rooms, FakeLiveKit.dispatches = [], []
    app, _ = make_app()
    s = app.state.settings
    app.state.settings = s.model_copy(update={"secrets": s.secrets.model_copy(update={
        "livekit_url": "wss://example.livekit.cloud", "livekit_api_key": "k", "livekit_api_secret": "s" * 32})})
    client = TestClient(app)
    got = client.post("/api/intake", json={"area": "Gachibowli"})
    assert got.status_code == 201 and got.json()["room"].startswith("intake-") and got.json()["token"]
    agent, room, meta = FakeLiveKit.dispatches[0]
    assert agent == app.state.settings.intake_agent_name and room == got.json()["room"]
    assert '"Gachibowli"' in meta
    limit = int(app.state.settings.raw["intake"]["max_open"])
    FakeLiveKit.rooms = [f"intake-{i}" for i in range(limit)]
    assert client.post("/api/intake", json={}).status_code == 429
