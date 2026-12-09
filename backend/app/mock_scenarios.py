"""MOCK commerce app: emits the same events a real payment/order service would send.

Used by the dashboard's demo buttons and by tests. Events go through the normal
ingestion path, so the demo exercises the real pipeline.
"""
import uuid
from datetime import datetime, timezone

from .ingest import ingest_event
from .schemas import EventIn

_last_events: list[EventIn] = []


def _ts() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _evt(event_type: str, txn: str, order: str | None, cust: str, amount: float, **extra) -> EventIn:
    return EventIn(event_id=f"evt_{uuid.uuid4().hex[:10]}", event_type=event_type, occurred_at=_ts(),
                   tenant_id="demo_shop", transaction_ref=txn, order_ref=order, customer_ref=cust,
                   amount=amount, currency="INR", correlation_id=f"corr_{txn}", **extra)


def run(name: str) -> dict:
    s = uuid.uuid4().hex[:5]
    events: list[EventIn]
    if name == "happy_path":
        events = [_evt("payment.succeeded", f"txn_ok_{s}", f"order_ok_{s}", "cust_happy", 899, provider_status="success"),
                  _evt("order.created", f"txn_ok_{s}", f"order_ok_{s}", "cust_happy", 899)]
    elif name == "silent_failure":
        # Payment succeeds; order service silently never creates the order.
        events = [_evt("payment.succeeded", f"txn_{s}", f"order_{s}", "cust_demo_789", 1499, provider_status="success")]
    elif name == "retry_success":
        events = [_evt("payment.failed", f"txn_retry_{s}", f"order_retry_{s}", "cust_retry", 650, error_code="BANK_TIMEOUT"),
                  _evt("payment.succeeded", f"txn_retry_{s}", f"order_retry_{s}", "cust_retry", 650, provider_status="success"),
                  _evt("order.created", f"txn_retry_{s}", f"order_retry_{s}", "cust_retry", 650)]
    elif name == "duplicate_payment":
        events = [_evt("payment.succeeded", f"txn_dupA_{s}", f"order_dup_{s}", "cust_dup", 1200, provider_status="success"),
                  _evt("payment.succeeded", f"txn_dupB_{s}", f"order_dup_{s}", "cust_dup", 1200, provider_status="success"),
                  _evt("order.created", f"txn_dupA_{s}", f"order_dup_{s}", "cust_dup", 1200)]
    elif name == "high_value_failure":
        events = [_evt("payment.succeeded", f"txn_big_{s}", f"order_big_{s}", "cust_vip", 7999, provider_status="success")]
    elif name == "replay_last":
        if not _last_events:
            return {"scenario": name, "results": [], "note": "nothing to replay yet"}
        events = list(_last_events)
    else:
        raise ValueError(f"unknown scenario '{name}'")

    results = [{"event_id": e.event_id, "event_type": e.event_type, "transaction_ref": e.transaction_ref,
                "status": ingest_event(e)} for e in events]
    if name != "replay_last":
        _last_events[:] = events
    return {"scenario": name, "results": results}


SCENARIOS = ["happy_path", "silent_failure", "retry_success", "duplicate_payment", "high_value_failure", "replay_last"]
