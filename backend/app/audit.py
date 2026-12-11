"""Writing to the audit log.

The database numbers each event, stamps the time and computes the hashes (migration 0001);
this helper only supplies what happened. Keep payloads small: counts, ids and hashes,
never complaint text or personal data.
"""

import json
from typing import Any
from uuid import UUID

import psycopg


def record_event(
    conn: psycopg.Connection,
    *,
    action: str,
    entity_type: str,
    entity_id: str | int,
    payload: dict[str, Any] | None = None,
    actor_id: UUID | None = None,
) -> tuple[int, bytes]:
    """Add one event in the caller's transaction. Returns (seq, event_hash)."""
    row = conn.execute(
        "INSERT INTO audit.event (actor_id, actor_kind, action, entity_type, entity_id, payload) "
        "VALUES (%s, %s, %s, %s, %s, %s::jsonb) RETURNING seq, event_hash",
        (
            actor_id,
            "system" if actor_id is None else "user",
            action,
            entity_type,
            str(entity_id),
            json.dumps(payload or {}, sort_keys=True),
        ),
    ).fetchone()
    return row[0], bytes(row[1])
