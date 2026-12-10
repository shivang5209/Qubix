"""Event ingestion: validate -> dedupe -> update state projection.

Order-aware: a late `payment.failed` never overwrites an earlier `payment.succeeded`
(a failed attempt followed by a successful retry must not look like a failure).
"""
import json
import sqlite3

from .db import audit, connect, now_iso, parse_ts
from .schemas import EventIn


def ingest_event(event: EventIn) -> str:
    """Returns 'accepted' or 'duplicate_ignored'."""
    with connect() as conn:
        return apply_event(conn, event)


def apply_event(conn: sqlite3.Connection, event: EventIn) -> str:
    """Apply an event inside the caller's transaction."""
    try:
        conn.execute(
            "INSERT INTO events (event_id, tenant_id, event_type, correlation_id, occurred_at, received_at, payload)"
            " VALUES (?,?,?,?,?,?,?)",
            (event.event_id, event.tenant_id, event.event_type, event.correlation_id,
             event.occurred_at, now_iso(), event.model_dump_json()),
        )
    except sqlite3.IntegrityError:
        audit(conn, None, "ingest", "duplicate_event_ignored", {"event_id": event.event_id},
              tenant_id=event.tenant_id)
        return "duplicate_ignored"

    if event.event_type.startswith("payment."):
        _apply_payment(conn, event)
    elif event.event_type == "order.created":
        _apply_order(conn, event)
    return "accepted"


def _apply_payment(conn, e: EventIn) -> None:
    new_status = "succeeded" if e.event_type == "payment.succeeded" else "failed"
    row = conn.execute(
        "SELECT status, last_event_at FROM payments WHERE tenant_id=? AND transaction_ref=?",
        (e.tenant_id, e.transaction_ref),
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO payments (tenant_id, transaction_ref, order_ref, customer_ref, amount, currency, status, last_event_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (e.tenant_id, e.transaction_ref, e.order_ref, e.customer_ref, e.amount, e.currency, new_status, e.occurred_at),
        )
        return
    # 'succeeded' is terminal for a transaction; ignore out-of-order failures.
    if row["status"] == "succeeded" and new_status == "failed":
        return
    if parse_ts(e.occurred_at) < parse_ts(row["last_event_at"]) and new_status != "succeeded":
        return
    conn.execute(
        "UPDATE payments SET status=?, last_event_at=?, order_ref=COALESCE(?, order_ref),"
        " amount=COALESCE(?, amount) WHERE tenant_id=? AND transaction_ref=?",
        (new_status, e.occurred_at, e.order_ref, e.amount, e.tenant_id, e.transaction_ref),
    )


def _apply_order(conn, e: EventIn) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO orders (tenant_id, order_ref, transaction_ref, customer_ref, status, created_at)"
        " VALUES (?,?,?,?,?,?)",
        (e.tenant_id, e.order_ref, e.transaction_ref, e.customer_ref, "created", e.occurred_at),
    )


def payload_of(row) -> dict:
    return json.loads(row["payload"])
