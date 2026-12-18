"""Section status log (spec section-status): append-only events, corrected only by
retract events. The current status is computed in sections.CURRENT_STATUS_SQL."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from farmtwin.services import sections
from farmtwin.services.common import lock, parse_utc, uid
from farmtwin.services.errors import ServiceError, id_conflict, not_found
from farmtwin.services.ingest import iso_z

STATUSES = (
    "planned",
    "land_preparation",
    "sown",
    "growing",
    "harvesting",
    "harvested",
    "fallow",
)
FUTURE_TOLERANCE = timedelta(hours=1)

_SELECT = """
    SELECT e.*, r.id AS retracted_by
    FROM section_status_event e
    LEFT JOIN section_status_event r ON r.retracts = e.id
"""


def event_json(row) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "section_id": str(row["section_id"]),
        "kind": row["kind"],
        "status": row["status"],
        "retracts": uid(row["retracts"]),
        "happened_at": iso_z(row["happened_at"]),
        "entered_at": iso_z(row["entered_at"]),
        "received_at": iso_z(row["received_at"]),
        "note": row["note"],
        "retracted": row["retracted_by"] is not None,
        "retracted_by": uid(row["retracted_by"]),
    }


def _get(conn: Connection, event_id: uuid.UUID):
    return conn.execute(text(_SELECT + " WHERE e.id = :id"), {"id": event_id}).mappings().first()


def append(conn: Connection, section_id: uuid.UUID, body: dict[str, Any]) -> tuple[dict, bool]:
    """A status event {id, status, happened_at, entered_at, note?} or a retract event
    {id, retracts, entered_at, note?}. Returns (event, created)."""
    event_id: uuid.UUID = body["id"]
    retracts: uuid.UUID | None = body.get("retracts")
    note = body.get("note")
    if note is not None and not isinstance(note, str):
        raise ServiceError(422, "invalid_note", "note must be text")
    entered_at = parse_utc(body.get("entered_at"), "entered_at")
    if retracts is not None:
        if body.get("status") is not None or body.get("happened_at") is not None:
            raise ServiceError(422, "invalid_event", "A retract event has no status or happened_at")
        kind, status, happened_at = "retract", None, entered_at
    else:
        kind, status = "status", body.get("status")
        if status not in STATUSES:
            raise ServiceError(
                422,
                "invalid_status",
                f"status must be one of {', '.join(STATUSES)}; got {status!r}",
            )
        happened_at = parse_utc(body.get("happened_at"), "happened_at")

    lock(conn, "event", event_id)
    existing = _get(conn, event_id)
    if existing is not None:
        same = (
            existing["section_id"] == section_id
            and existing["kind"] == kind
            and existing["status"] == status
            and existing["retracts"] == retracts
            and existing["happened_at"] == happened_at
            and existing["entered_at"] == entered_at
            and existing["note"] == note
        )
        if not same:
            raise id_conflict("event", event_id)
        return event_json(existing), False

    sections.get_row(conn, section_id)  # 404 if unknown
    if kind == "status" and happened_at > datetime.now(UTC) + FUTURE_TOLERANCE:
        raise ServiceError(
            422,
            "happened_at_in_future",
            "happened_at is more than 1 hour after the server time; check the phone's clock",
        )
    if kind == "retract":
        lock(conn, "retract", retracts)
        target = _get(conn, retracts)
        if target is None or target["section_id"] != section_id:
            raise not_found("event", retracts)
        if target["kind"] != "status":
            raise ServiceError(422, "cannot_retract_retract", "A retract event cannot be retracted")
        if target["retracted_by"] is not None:
            raise ServiceError(
                409,
                "already_retracted",
                f"Event {retracts} was already retracted by {target['retracted_by']}",
                retracted_by=str(target["retracted_by"]),
            )
    try:
        with conn.begin_nested():
            conn.execute(
                text(
                    "INSERT INTO section_status_event (id, section_id, kind, status, retracts, "
                    "happened_at, entered_at, note) "
                    "VALUES (:id, :s, :k, :st, :r, :h, :e, :n)"
                ),
                {
                    "id": event_id,
                    "s": section_id,
                    "k": kind,
                    "st": status,
                    "r": retracts,
                    "h": happened_at,
                    "e": entered_at,
                    "n": note,
                },  # fmt: skip
            )
    except IntegrityError as e:  # the unique index caught a concurrent retraction
        if "retract_once" in str(e.orig):
            raise ServiceError(
                409, "already_retracted", f"Event {retracts} was already retracted"
            ) from None
        raise
    return event_json(_get(conn, event_id)), True


def history(conn: Connection, section_id: uuid.UUID) -> list[dict]:
    """Every event, retract events included, by happened_at (then entered_at, id)."""
    sections.get_row(conn, section_id)
    rows = conn.execute(
        text(_SELECT + " WHERE e.section_id = :s ORDER BY e.happened_at, e.entered_at, e.id"),
        {"s": section_id},
    ).mappings()
    return [event_json(r) for r in rows]
