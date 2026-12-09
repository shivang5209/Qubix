"""MOCK payment gateway — stands in for the real provider (Razorpay, Stripe, ...).

The platform never trusts an event or a log line alone: before opening an incident
or moving money it re-reads the provider's authoritative state through this module.
In the MVP that "provider" is just our payments table plus an in-memory refund ledger.
NO REAL MONEY MOVES ANYWHERE.
"""
import uuid

from .db import connect


class GatewayUnavailable(Exception):
    pass


_state = {"reachable": True}
_refunds: dict[str, dict] = {}  # idempotency_key -> refund record


def set_reachable(reachable: bool) -> None:
    _state["reachable"] = reachable


def is_reachable() -> bool:
    return _state["reachable"]


def reset() -> None:
    _state["reachable"] = True
    _refunds.clear()


def get_payment_status(tenant_id: str, transaction_ref: str) -> str | None:
    if not _state["reachable"]:
        raise GatewayUnavailable("payment provider did not respond")
    with connect() as conn:
        row = conn.execute(
            "SELECT status FROM payments WHERE tenant_id=? AND transaction_ref=?",
            (tenant_id, transaction_ref),
        ).fetchone()
    return row["status"] if row else None


def mock_refund(transaction_ref: str, amount: float | None, idempotency_key: str) -> dict:
    """Idempotent: the same key always returns the same refund, never a second one."""
    if not _state["reachable"]:
        raise GatewayUnavailable("payment provider did not respond")
    if idempotency_key in _refunds:
        return _refunds[idempotency_key]
    record = {
        "refund_id": f"mock_rfnd_{uuid.uuid4().hex[:10]}",
        "transaction_ref": transaction_ref,
        "amount": amount,
        "status": "settled",  # a real provider would go initiated -> settled later
        "mocked": True,
    }
    _refunds[idempotency_key] = record
    return record


def get_refund_status(refund_id: str) -> str | None:
    for record in _refunds.values():
        if record["refund_id"] == refund_id:
            return record["status"]
    return None
