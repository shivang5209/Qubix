"""Policy-gated, idempotent, verify-before-acting execution of MOCK actions.

Sequence for every action:
1. state guard     - incident must be awaiting_approval (or detected, for auto actions)
2. re-verify       - re-read order + provider state NOW; the world may have changed
3. idempotency     - one action per (incident, action_type), enforced by a DB primary key
4. execute (mock)  - mock gateway call, nothing real
5. verify outcome  - read refund status back from the provider, not just the call's response
6. audit + notify  - every step recorded; customer message prepared
"""
import json
import sqlite3

from . import gateway
from . import state_machine as sm
from .config import TENANTS
from .db import audit, connect, money, now_iso
from .detection import get_incident, set_state


class ActionError(Exception):
    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


def approve(inc_id: str, actor: str) -> dict:
    incident = get_incident(inc_id)
    if not incident:
        raise ActionError("incident not found", 404)
    if incident["state"] != sm.AWAITING_APPROVAL:
        raise ActionError(f"incident is '{incident['state']}', not awaiting approval")
    with connect() as conn:
        audit(conn, inc_id, actor, "approval_granted", {"action": incident["policy_decision"]["action"]})
    return execute_action(inc_id, actor)


def escalate(inc_id: str, actor: str, note: str | None) -> dict:
    incident = get_incident(inc_id)
    if not incident:
        raise ActionError("incident not found", 404)
    try:
        set_state(inc_id, sm.ESCALATED, actor, {"note": note or "escalated manually"})
    except sm.InvalidTransition as exc:
        raise ActionError(str(exc))
    return get_incident(inc_id)


def execute_action(inc_id: str, actor: str) -> dict:
    incident = get_incident(inc_id)
    if not incident:
        raise ActionError("incident not found", 404)
    if incident["state"] not in (sm.DETECTED, sm.AWAITING_APPROVAL):
        raise ActionError(f"incident is '{incident['state']}', not executable")
    action_type = (incident.get("policy_decision") or {}).get("action")
    if action_type != "mock_refund":
        raise ActionError(f"no executable action on this incident ({action_type})")

    # 2. Re-verify current state immediately before acting.
    with connect() as conn:
        order = conn.execute(
            "SELECT 1 FROM orders WHERE tenant_id=? AND (transaction_ref=? OR order_ref=?)",
            (incident["tenant_id"], incident["transaction_ref"], incident["order_ref"]),
        ).fetchone()
    if incident["type"] == "ORDER_NOT_CREATED_AFTER_PAYMENT" and order:
        set_state(inc_id, sm.DISMISSED, actor, {"reason": "order appeared before action (race); no refund"},
                  outcome={"result": "no_action_needed", "reason": "order now exists"})
        return get_incident(inc_id)
    try:
        status = gateway.get_payment_status(incident["tenant_id"], incident["transaction_ref"])
    except gateway.GatewayUnavailable:
        set_state(inc_id, sm.VERIFICATION_PENDING, actor, {"reason": "provider unreachable at execution time"})
        raise ActionError("payment provider unreachable; incident parked as verification_pending", 503)
    if status != "succeeded":
        set_state(inc_id, sm.DISMISSED, actor, {"reason": f"provider now reports '{status}'"},
                  outcome={"result": "no_action_needed"})
        return get_incident(inc_id)

    # 3. Idempotency: claim the action slot; a second attempt finds it taken.
    key = f"{inc_id}:{action_type}"
    try:
        with connect() as conn:
            conn.execute("INSERT INTO actions (idempotency_key, incident_id, action_type, status, created_at)"
                         " VALUES (?,?,?,?,?)", (key, inc_id, action_type, "started", now_iso()))
    except sqlite3.IntegrityError:
        with connect() as conn:
            audit(conn, inc_id, actor, "duplicate_action_blocked", {"idempotency_key": key})
        return get_incident(inc_id)

    # 4. Execute (MOCK).
    refund = gateway.mock_refund(incident["transaction_ref"], incident["amount"], idempotency_key=key)
    with connect() as conn:
        conn.execute("UPDATE actions SET status='executed', result=? WHERE idempotency_key=?", (json.dumps(refund), key))
        conn.execute("UPDATE payments SET refund_status='mock_refunded' WHERE tenant_id=? AND transaction_ref=?",
                     (incident["tenant_id"], incident["transaction_ref"]))
        audit(conn, inc_id, actor, "action_executed", {"action": action_type, "result": refund, "mocked": True})
    set_state(inc_id, sm.ACTION_EXECUTED, actor, {"action": action_type})

    # 5. Verify the outcome by reading it back.
    settled = gateway.get_refund_status(refund["refund_id"]) == "settled"
    notify = TENANTS[incident["tenant_id"]]["notify_customer"]
    reason = ("a duplicate charge" if incident["type"] == "DUPLICATE_PAYMENT"
              else "a payment without a created order")
    outcome = {
        "result": "refund_settled" if settled else "refund_pending",
        "refund_id": refund["refund_id"],
        "amount": incident["amount"],
        "mocked": True,
        "customer_message": (
            f"We found {reason} on payment {incident['transaction_ref']} "
            + (f"and refunded {money(incident['amount'], (incident.get('evidence') or {}).get('currency'))} "
               f"(ref {refund['refund_id']}). " if settled
               else f"and started a refund (ref {refund['refund_id']}); it is still pending. ")
            + "This is a demo: No real money has moved."
        ) if notify else None,
    }
    if settled:
        set_state(inc_id, sm.RESOLVED, "verifier", {"refund_id": refund["refund_id"]}, outcome=outcome)
    else:
        with connect() as conn:
            conn.execute("UPDATE incidents SET outcome=? WHERE id=?", (json.dumps(outcome), inc_id))
    return get_incident(inc_id)
