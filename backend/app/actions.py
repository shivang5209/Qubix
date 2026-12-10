"""Policy-gated mock recovery, serialized with merchant order writes."""
import json

from . import gateway
from . import state_machine as sm
from .config import TENANTS
from .db import audit, connect, money, now_iso, row_to_incident
from .detection import get_incident, set_state, transition


class ActionError(Exception):
    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


def proposal_version(conn, inc_id: str) -> int | None:
    return conn.execute(
        "SELECT MAX(id) FROM audit_log WHERE incident_id=? AND step='policy_decision'", (inc_id,),
    ).fetchone()[0]


def approve(inc_id: str, actor: str, version: int | None = None) -> dict:
    return _execute(inc_id, actor, approval=True, version=version)


def escalate(inc_id: str, actor: str, note: str | None) -> dict:
    incident = get_incident(inc_id)
    if not incident:
        raise ActionError("incident not found", 404)
    try:
        set_state(inc_id, sm.ESCALATED, actor, {"note": note or "escalated manually"})
    except sm.InvalidTransition as exc:
        raise ActionError(str(exc)) from exc
    return get_incident(inc_id)


def execute_action(inc_id: str, actor: str) -> dict:
    return _execute(inc_id, actor, approval=False)


def _execute(inc_id: str, actor: str, *, approval: bool, version: int | None = None) -> dict:
    unavailable = False
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
        if not row:
            raise ActionError("incident not found", 404)
        incident = row_to_incident(row)
        required_state = sm.AWAITING_APPROVAL if approval else sm.DETECTED
        if incident["state"] != required_state:
            raise ActionError(f"incident is '{incident['state']}', not '{required_state}'")
        if version is not None and version != proposal_version(conn, inc_id):
            raise ActionError("the proposal changed; reload the incident")
        decision = incident["policy_decision"] or {}
        action = decision.get("action")
        if action != "mock_refund":
            raise ActionError(f"no executable action on this incident ({action})")
        policy = TENANTS[incident["tenant_id"]]
        if action not in policy["allowed_actions"] or (action in policy["approval_required_for"] and not approval):
            raise ActionError("current tenant policy blocks the action")
        key = f"{inc_id}:{action}"
        if conn.execute("SELECT 1 FROM actions WHERE idempotency_key=?", (key,)).fetchone():
            raise ActionError("action has already been claimed")
        if approval:
            audit(conn, inc_id, actor, "approval_granted", {"action": action})
        order = conn.execute(
            "SELECT 1 FROM orders WHERE tenant_id=? AND (transaction_ref=? OR order_ref=?)",
            (incident["tenant_id"], incident["transaction_ref"], incident["order_ref"]),
        ).fetchone()
        if incident["type"] == "ORDER_NOT_CREATED_AFTER_PAYMENT" and order:
            transition(conn, inc_id, sm.DISMISSED, actor, {"reason": "order appeared before action"},
                       {"result": "no_action_needed", "reason": "order now exists"})
        else:
            try:
                status = gateway.get_payment_status(incident["tenant_id"], incident["transaction_ref"])
                if status != "succeeded":
                    transition(conn, inc_id, sm.DISMISSED, actor, {"reason": f"provider now reports '{status}'"},
                               {"result": "no_action_needed"})
                else:
                    _refund(conn, incident, actor, key, policy["notify_customer"])
            except gateway.GatewayUnavailable:
                transition(conn, inc_id, sm.VERIFICATION_PENDING, actor, {"reason": "provider unreachable"})
                unavailable = True
    if unavailable:
        raise ActionError("payment provider unreachable; incident parked as verification_pending", 503)
    return get_incident(inc_id)


def _refund(conn, incident: dict, actor: str, key: str, notify: bool) -> None:
    inc_id = incident["id"]
    refund = gateway.mock_refund(incident["transaction_ref"], incident["amount"], idempotency_key=key)
    conn.execute(
        "INSERT INTO actions (idempotency_key, incident_id, action_type, status, result, created_at)"
        " VALUES (?,?,'mock_refund','executed',?,?)", (key, inc_id, json.dumps(refund), now_iso()),
    )
    audit(conn, inc_id, actor, "action_executed", {"action": "mock_refund", "result": refund, "mocked": True})
    transition(conn, inc_id, sm.ACTION_EXECUTED, actor, {"action": "mock_refund"})
    settled = gateway.get_refund_status(refund["refund_id"]) == "settled"
    reason = ("a duplicate charge" if incident["type"] == "DUPLICATE_PAYMENT"
              else "a payment without a created order")
    result = "settled" if settled else "pending"
    outcome = {
        "result": f"refund_{result}", "refund_id": refund["refund_id"], "amount": incident["amount"], "mocked": True,
        "customer_message": (
            f"We found {reason} on payment {incident['transaction_ref']} "
            + (f"and refunded {money(incident['amount'], (incident.get('evidence') or {}).get('currency'))} "
               f"(ref {refund['refund_id']}). " if settled
               else f"and started a refund (ref {refund['refund_id']}); it is still pending. ")
            + "This is a demo: No real money has moved."
        ) if notify else None,
    }
    if settled:
        conn.execute("UPDATE payments SET refund_status='mock_refunded' WHERE tenant_id=? AND transaction_ref=?",
                     (incident["tenant_id"], incident["transaction_ref"]))
        transition(conn, inc_id, sm.RESOLVED, "verifier", {"refund_id": refund["refund_id"]}, outcome)
    else:
        conn.execute("UPDATE incidents SET outcome=? WHERE id=?", (json.dumps(outcome), inc_id))
