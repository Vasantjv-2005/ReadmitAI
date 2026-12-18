from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING

from app.core.database import database

COLLECTION_NAME = "users"


def ensure_user_indexes() -> None:
    """Create indexes on users idempotently."""
    collection = database[COLLECTION_NAME]
    collection.create_index(
        [("email_normalized", ASCENDING)],
        unique=True,
        name="uniq_user_email_normalized",
    )
    collection.create_index(
        [("role", ASCENDING), ("is_active", ASCENDING)],
        name="idx_user_role_active",
    )
    collection.create_index(
        [("patient_id", ASCENDING)],
        name="idx_user_patient_id",
    )


def _serialize(doc: dict) -> dict:
    serialized = dict(doc)
    serialized["id"] = str(serialized.pop("_id"))
    return serialized


def create_user(
    name: str,
    email_normalized: str,
    password_hash: str,
    role: str,
    is_active: bool = True,
    hospital_name: str | None = None,
    patient_id: str | None = None,
) -> dict:
    """Insert a new staff or patient user document and return serialized fields."""
    now = datetime.now(timezone.utc)
    document = {
        "name": name,
        "email_normalized": email_normalized,
        "password_hash": password_hash,
        "role": role,
        "is_active": is_active,
        "created_at": now,
        "updated_at": now,
        "last_login_at": None,
    }
    if hospital_name and hospital_name.strip():
        clean_hosp = hospital_name.strip()
        document["hospital_name"] = clean_hosp
        document["hospital_name_normalized"] = clean_hosp.lower()
    if patient_id and patient_id.strip():
        document["patient_id"] = patient_id.strip()
    result = database[COLLECTION_NAME].insert_one(document)
    document["_id"] = result.inserted_id
    return _serialize(document)


def get_user_by_email(email_normalized: str) -> dict | None:
    """Fetch a user document (including password_hash) by normalized email."""
    doc = database[COLLECTION_NAME].find_one({"email_normalized": email_normalized})
    return _serialize(doc) if doc else None


def get_user_by_patient_id(patient_id: str) -> dict | None:
    """Fetch a patient portal user document by linked patient_id."""
    pid = patient_id.strip()
    if not pid:
        return None
    doc = database[COLLECTION_NAME].find_one(
        {"role": "patient", "patient_id": {"$regex": f"^{pid}$", "$options": "i"}}
    )
    return _serialize(doc) if doc else None


def get_user_by_id(user_id: str) -> dict | None:
    """Fetch a user document by ObjectId string."""
    try:
        oid = ObjectId(user_id)
    except InvalidId:
        return None
    doc = database[COLLECTION_NAME].find_one({"_id": oid})
    return _serialize(doc) if doc else None


def list_users(limit: int = 100) -> list[dict]:
    """List staff users ordered by created_at descending."""
    cursor = (
        database[COLLECTION_NAME]
        .find()
        .sort("created_at", DESCENDING)
        .limit(limit)
    )
    return [_serialize(doc) for doc in cursor]


def update_last_login(user_id: str) -> None:
    """Update last_login_at timestamp for a user."""
    try:
        oid = ObjectId(user_id)
    except InvalidId:
        return
    now = datetime.now(timezone.utc)
    database[COLLECTION_NAME].update_one(
        {"_id": oid},
        {"$set": {"last_login_at": now, "updated_at": now}},
    )


def update_user_status(user_id: str, is_active: bool) -> dict | None:
    """Activate or deactivate a staff user account."""
    try:
        oid = ObjectId(user_id)
    except InvalidId:
        return None
    now = datetime.now(timezone.utc)
    doc = database[COLLECTION_NAME].find_one_and_update(
        {"_id": oid},
        {"$set": {"is_active": is_active, "updated_at": now}},
        return_document=True,
    )
    return _serialize(doc) if doc else None


def update_user_role(user_id: str, role: str) -> dict | None:
    """Update a staff user's role."""
    try:
        oid = ObjectId(user_id)
    except InvalidId:
        return None
    now = datetime.now(timezone.utc)
    doc = database[COLLECTION_NAME].find_one_and_update(
        {"_id": oid},
        {"$set": {"role": role, "updated_at": now}},
        return_document=True,
    )
    return _serialize(doc) if doc else None


def delete_user(user_id: str) -> bool:
    """Delete a user by ObjectId string (used only for isolated test cleanup)."""
    try:
        oid = ObjectId(user_id)
    except InvalidId:
        return False
    result = database[COLLECTION_NAME].delete_one({"_id": oid})
    return result.deleted_count == 1
