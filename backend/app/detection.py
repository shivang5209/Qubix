"""Deterministic detection (reconciliation). Rules find failures; the agent only explains.

Rule 1 ORDER_NOT_CREATED_AFTER_PAYMENT: payment succeeded, grace period passed, no order.
Rule 2 DUPLICATE_PAYMENT: one order_ref with more than one successful payment.
Before opening an incident we re-check the provider (mock gateway). If it is unreachable
the incident is parked in `verification_pending` - we never assume success or failure.
"""
import json
import uuid
from datetime import datetime, timedelta, timezone

from . import agent, gateway, policy
from . import state_machine as sm
from .config import TENANTS
from .db import audit, connect, now_iso, parse_ts, row_to_incident

SEVERITY = {"ORDER_NOT_CREATED_AFTER_PAYMENT": "high", "DUPLICATE_PAYMENT": "medium", "CUSTOMER_REPORTED": "medium"}


def run_detection(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    summary = {"opened": [], "reverified": []}
    for tenant_id, cfg in TENANTS.items():
        summary["reverified"] += _reverify_pending(tenant_id, cfg)
        summary["opened"] += _missing_orders(tenant_id, cfg, now)
        summary["opened"] += _duplicate_payments(tenant_id, cfg)
    return summary


def _missing_orders(tenant_id: str, cfg: dict, now: datetime) -> list[str]:
    cutoff = now - timedelta(seconds=cfg["grace_period_seconds"])
    opened = []
    with connect() as conn:
        candidates = conn.execute(
            """SELECT p.* FROM payments p
               WHERE p.tenant_id=? AND p.status='succeeded' AND p.refund_status IS NULL
                 AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.tenant_id=p.tenant_id
                                 AND (o.transaction_ref=p.transaction_ref OR o.order_ref=p.order_ref))
                 AND NOT EXISTS (SELECT 1 FROM incidents i WHERE i.tenant_id=p.tenant_id
                                 AND i.type='ORDER_NOT_CREATED_AFTER_PAYMENT' AND i.transaction_ref=p.transaction_ref)""",
            (tenant_id,),
        ).fetchall()
    for p in candidates:
        if parse_ts(p["last_event_at"]) > cutoff:
            continue  # still inside grace period
        evidence = {
            "payment_event_status": p["status"],
            "order_found": False,
            "grace_period_seconds": cfg["grace_period_seconds"],
            "payment_confirmed_at": p["last_event_at"],
            "checked_at": now.isoformat(timespec="seconds"),
            "currency": p["currency"],
        }
        inc_id = _open_incident(tenant_id, cfg, "ORDER_NOT_CREATED_AFTER_PAYMENT", p, evidence)
        if inc_id:
            opened.append(inc_id)
    return opened


def _duplicate_payments(tenant_id: str, cfg: dict) -> list[str]:
    opened = []
    with connect() as conn:
        groups = conn.execute(
            """SELECT order_ref, GROUP_CONCAT(transaction_ref) AS txns FROM payments
               WHERE tenant_id=? AND status='succeeded' AND order_ref IS NOT NULL
               GROUP BY order_ref HAVING COUNT(*) > 1""",
            (tenant_id,),
        ).fetchall()
        rows_by_order = {}
        for g in groups:
            rows_by_order[g["order_ref"]] = conn.execute(
                "SELECT * FROM payments WHERE tenant_id=? AND order_ref=? AND status='succeeded' ORDER BY last_event_at",
                (tenant_id, g["order_ref"]),
            ).fetchall()
    for order_ref, rows in rows_by_order.items():
        txns = [r["transaction_ref"] for r in rows]
        for dup in rows[1:]:  # keep the first, flag the rest
            if dup["refund_status"]:
                continue
            evidence = {"transaction_refs": txns, "kept_transaction": txns[0], "currency": dup["currency"]}
            inc_id = _open_incident(tenant_id, cfg, "DUPLICATE_PAYMENT", dup, evidence)
            if inc_id:
                opened.append(inc_id)
    return opened


def _open_incident(tenant_id: str, cfg: dict, itype: str, payment, evidence: dict) -> str | None:
    """Create an incident once (UNIQUE constraint), verify with the provider, analyse, apply policy."""
    inc_id = f"inc_{uuid.uuid4().hex[:8]}"
    ts = now_iso()
    with connect() as conn:
        cur = conn.execute(
            """INSERT OR IGNORE INTO incidents (id, tenant_id, type, severity, state, transaction_ref, order_ref,
               customer_ref, amount, summary, evidence, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (inc_id, tenant_id, itype, SEVERITY[itype], sm.DETECTED, payment["transaction_ref"], payment["order_ref"],
             payment["customer_ref"], payment["amount"], itype.replace("_", " ").title(), json.dumps(evidence), ts, ts),
        )
        if cur.rowcount == 0:
            return None
        audit(conn, inc_id, "detector", "incident_detected", {"type": itype, "evidence": evidence})
    _verify_and_analyse(inc_id, cfg)
    return inc_id


def _verify_and_analyse(inc_id: str, cfg: dict) -> None:
    incident = get_incident(inc_id)
    try:
        provider_status = gateway.get_payment_status(incident["tenant_id"], incident["transaction_ref"])
    except gateway.GatewayUnavailable:
        _set_state(inc_id, sm.VERIFICATION_PENDING, "detector", {"reason": "payment provider unreachable"})
        return
    if provider_status != "succeeded":
        _set_state(inc_id, sm.DISMISSED, "detector", {"reason": f"provider reports '{provider_status}'"})
        return

    evidence = dict(incident["evidence"] or {})
    evidence["provider_verified_status"] = provider_status
    incident["evidence"] = evidence
    analysis = agent.analyze(incident, cfg)
    decision = policy.decide(cfg, incident, analysis)
    with connect() as conn:
        conn.execute("UPDATE incidents SET evidence=?, analysis=?, policy_decision=?, updated_at=? WHERE id=?",
                     (json.dumps(evidence), json.dumps(analysis), json.dumps(decision), now_iso(), inc_id))
        audit(conn, inc_id, f"agent:{analysis['engine']}", "analysis_completed", analysis)
        audit(conn, inc_id, "policy_engine", "policy_decision", decision)

    if decision["decision"] == "escalate":
        _set_state(inc_id, sm.ESCALATED, "policy_engine", {"reasons": decision["reasons"]})
    elif decision["decision"] == "require_approval":
        _set_state(inc_id, sm.AWAITING_APPROVAL, "policy_engine", {"action": decision["action"]})
    else:
        from .actions import execute_action  # local import avoids a cycle

        execute_action(inc_id, actor="policy_engine:auto")


def _reverify_pending(tenant_id: str, cfg: dict) -> list[str]:
    if not gateway.is_reachable():
        return []
    with connect() as conn:
        rows = conn.execute("SELECT id FROM incidents WHERE tenant_id=? AND state=?",
                            (tenant_id, sm.VERIFICATION_PENDING)).fetchall()
    done = []
    for r in rows:
        _set_state(r["id"], sm.DETECTED, "detector", {"reason": "provider reachable again, re-verifying"})
        _verify_and_analyse(r["id"], cfg)
        done.append(r["id"])
    return done


def get_incident(inc_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
    return row_to_incident(row) if row else None


def _set_state(inc_id: str, new_state: str, actor: str, detail: dict | None = None, outcome: dict | None = None) -> None:
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        transition(conn, inc_id, new_state, actor, detail, outcome)


def transition(conn, inc_id: str, new_state: str, actor: str, detail=None, outcome=None) -> None:
    current = conn.execute("SELECT state FROM incidents WHERE id=?", (inc_id,)).fetchone()["state"]
    sm.check(current, new_state)
    if outcome is not None:
        conn.execute("UPDATE incidents SET state=?, outcome=?, updated_at=? WHERE id=?",
                     (new_state, json.dumps(outcome), now_iso(), inc_id))
    else:
        conn.execute("UPDATE incidents SET state=?, updated_at=? WHERE id=?", (new_state, now_iso(), inc_id))
    audit(conn, inc_id, actor, f"state:{current}->{new_state}", detail)


set_state = _set_state
