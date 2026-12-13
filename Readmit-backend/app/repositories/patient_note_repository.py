from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING

from app.core.database import database

COLLECTION_NAME = "patient_notes"


def ensure_patient_note_indexes() -> None:
    """Create indexes on patient_notes idempotently."""
    collection = database[COLLECTION_NAME]
    collection.create_index(
        [("patient_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_patient_notes_patient_created",
    )


def _serialize(doc: dict) -> dict:
    serialized = dict(doc)
    serialized["id"] = str(serialized.pop("_id"))
    return serialized


def create_patient_note(
    patient_id: str,
    content: str,
    author_id: str,
    author_name: str,
    author_role: str,
) -> dict:
    """Insert a clinician/care-team note linked to patient_id."""
    now = datetime.now(timezone.utc)
    document = {
        "patient_id": patient_id,
        "content": content,
        "author_id": author_id,
        "author_name": author_name,
        "author_role": author_role,
        "created_at": now,
        "updated_at": now,
    }
    result = database[COLLECTION_NAME].insert_one(document)
    document["_id"] = result.inserted_id
    return _serialize(document)


def get_patient_note_by_id(note_id: str) -> dict | None:
    try:
        oid = ObjectId(note_id)
    except InvalidId:
        return None
    doc = database[COLLECTION_NAME].find_one({"_id": oid})
    return _serialize(doc) if doc else None


def list_patient_notes(patient_id: str, limit: int = 100) -> list[dict]:
    """List notes for a patient ordered by created_at descending."""
    cursor = (
        database[COLLECTION_NAME]
        .find({"patient_id": patient_id})
        .sort("created_at", DESCENDING)
        .limit(limit)
    )
    return [_serialize(doc) for doc in cursor]


def update_patient_note(note_id: str, content: str) -> dict | None:
    try:
        oid = ObjectId(note_id)
    except InvalidId:
        return None
    now = datetime.now(timezone.utc)
    doc = database[COLLECTION_NAME].find_one_and_update(
        {"_id": oid},
        {"$set": {"content": content, "updated_at": now}},
        return_document=True,
    )
    return _serialize(doc) if doc else None


def delete_patient_note(note_id: str) -> bool:
    try:
        oid = ObjectId(note_id)
    except InvalidId:
        return False
    result = database[COLLECTION_NAME].delete_one({"_id": oid})
    return result.deleted_count == 1
