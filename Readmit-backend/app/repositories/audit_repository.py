from datetime import datetime, timezone

from pymongo import ASCENDING, DESCENDING

from app.core.database import database

COLLECTION_NAME = "audit_events"


def ensure_audit_indexes() -> None:
    """Create indexes on audit_events idempotently."""
    collection = database[COLLECTION_NAME]
    collection.create_index([("created_at", DESCENDING)], name="idx_audit_created_at_desc")
    collection.create_index(
        [("event_type", ASCENDING), ("created_at", DESCENDING)],
        name="idx_audit_event_type_created",
    )


def log_audit_event(
    event_type: str,
    resource_type: str,
    resource_id: str | None = None,
    status: str = "success",
    metadata: dict | None = None,
) -> str:
    """
    Record an operational audit event.
    Metadata must contain only non-PII operational fields (counts, types, status).
    """
    document = {
        "event_type": event_type,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "status": status,
        "metadata": metadata or {},
        "created_at": datetime.now(timezone.utc),
    }
    result = database[COLLECTION_NAME].insert_one(document)
    return str(result.inserted_id)


def list_audit_events(
    event_type: str | None = None,
    limit: int = 50,
) -> list[dict]:
    """List recent audit events ordered by created_at descending."""
    query: dict = {}
    if event_type is not None:
        query["event_type"] = event_type
    cursor = (
        database[COLLECTION_NAME]
        .find(query)
        .sort("created_at", DESCENDING)
        .limit(limit)
    )
    events = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        events.append(doc)
    return events
