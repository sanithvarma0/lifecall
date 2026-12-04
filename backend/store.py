"""Firestore: the only module that reads or writes the database.

build/LLD.md, section 4. Collections are added here as each part is built.
"""

from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Iterable

from backend.settings import get_settings

FACILITIES = "facilities"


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
