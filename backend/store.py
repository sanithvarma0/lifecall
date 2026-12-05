"""Firestore: the only module that reads or writes the database.

build/LLD.md, section 4. Collections are added here as each part is built.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Iterable

from backend.settings import get_settings

FACILITIES = "facilities"
REQUESTS = "requests"
CALLS = "calls"
AUDIT = "audit_log"
EVENTS = "events"   # events/{request_id}/items/{seq}
# How long documents live (Firestore TTL on expire_at; DEPLOYMENT.md section 3).
KEEP = {REQUESTS: timedelta(days=30), CALLS: timedelta(days=7), AUDIT: timedelta(days=30), EVENTS: timedelta(days=7)}


@lru_cache
def db() -> Any:
    from google.cloud import firestore

    return firestore.Client(project=get_settings().models.project or None)


def now() -> datetime:
    return datetime.now(timezone.utc)


def _where(field: str, op: str, value: Any) -> Any:
    from google.cloud.firestore_v1.base_query import FieldFilter

    return FieldFilter(field, op, value)


def facility_ids(district_code: int) -> set[str]:
    query = db().collection(FACILITIES).where(filter=_where("district_code", "==", district_code)).select([])
    return {doc.id for doc in query.stream()}


def get_facility(facility_id: str) -> dict[str, Any] | None:
    snapshot = db().collection(FACILITIES).document(facility_id).get()
    return snapshot.to_dict() if snapshot.exists else None


def list_facilities(*, active_only: bool = True) -> list[dict[str, Any]]:
    query = db().collection(FACILITIES)
    if active_only:
        query = query.where(filter=_where("active", "==", True))
    return [doc.to_dict() | {"id": doc.id} for doc in query.stream()]


def new_id(prefix: str) -> str:
    return f"{prefix}_{now().strftime('%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"


def _create(collection: str, doc_id: str, data: dict[str, Any]) -> str:
    stamp = now()
    db().collection(collection).document(doc_id).set(
        {**data, "created_at": stamp, "expire_at": stamp + KEEP[collection]})
    return doc_id


def _update(collection: str, doc_id: str, fields: dict[str, Any]) -> None:
    db().collection(collection).document(doc_id).set({**fields, "updated_at": now()}, merge=True)


def _get(collection: str, doc_id: str) -> dict[str, Any] | None:
    snapshot = db().collection(collection).document(doc_id).get()
    return snapshot.to_dict() | {"id": doc_id} if snapshot.exists else None


# --- requests and calls (LLD section 4) ---------------------------------------

def create_request(data: dict[str, Any], request_id: str | None = None) -> str:
    return _create(REQUESTS, request_id or new_id("r"), data)


def update_request(request_id: str, fields: dict[str, Any]) -> None:
    _update(REQUESTS, request_id, fields)


def get_request(request_id: str) -> dict[str, Any] | None:
    return _get(REQUESTS, request_id)


def create_call(data: dict[str, Any], call_id: str) -> str:
    return _create(CALLS, call_id, data)


def update_call(call_id: str, fields: dict[str, Any]) -> None:
    _update(CALLS, call_id, fields)


def get_call(call_id: str) -> dict[str, Any] | None:
    return _get(CALLS, call_id)


def list_calls(request_id: str) -> list[dict[str, Any]]:
    query = db().collection(CALLS).where(filter=_where("request_id", "==", request_id))
    return [doc.to_dict() | {"id": doc.id} for doc in query.stream()]


def add_event(request_id: str, seq: int, data: dict[str, Any]) -> None:
    stamp = now()
    db().collection(EVENTS).document(request_id).collection("items").document(f"{seq:08d}").set(
        {**data, "seq": seq, "created_at": stamp, "expire_at": stamp + KEEP[EVENTS]})


def list_events(request_id: str, after_seq: int = 0) -> list[dict[str, Any]]:
    items = db().collection(EVENTS).document(request_id).collection("items")
    query = items.where(filter=_where("seq", ">", after_seq)).order_by("seq")
    return [doc.to_dict() for doc in query.stream()]


def last_event_seq(request_id: str) -> int:
    items = db().collection(EVENTS).document(request_id).collection("items")
    docs = list(items.order_by("seq", direction="DESCENDING").limit(1).stream())
    return int(docs[0].to_dict()["seq"]) if docs else 0


def audit(entry: dict[str, Any]) -> None:
    """Every can_dial / can_message decision, with its reason (LLD section 4)."""
    _create(AUDIT, new_id("a"), entry)


def recent_audit(limit: int = 12) -> list[dict[str, Any]]:
    """The latest audit entries, newest first (the console's Safeguards screen)."""
    from google.cloud import firestore

    query = db().collection(AUDIT).order_by("created_at", direction=firestore.Query.DESCENDING).limit(limit)
    return [doc.to_dict() for doc in query.stream()]


def upsert_facilities(docs: Iterable[tuple[str, dict[str, Any]]]) -> int:
    """Merge-write facility documents in batches (Firestore allows 500 writes per batch)."""
    client, count = db(), 0
    batch = client.batch()
    for facility_id, data in docs:
        batch.set(client.collection(FACILITIES).document(facility_id), data, merge=True)
        count += 1
        if count % 400 == 0:
            batch.commit()
            batch = client.batch()
    batch.commit()
    return count
