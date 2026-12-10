"""AI insights for operators: a direct 2-line summary and a few tips.

Not a chatbot. Each brief is built from real data in two layers:
1. rules: deterministic summary + tips, always available, and the facts handed to the AI;
2. AI (optional, Ollama or any configured provider): rewrites them more sharply, using ONLY those facts.
   Any AI line that mentions a number or reference not in the facts is rejected (rules are used instead).

Briefs are cached by a fingerprint of the data, so the dashboard's polling does not call the AI again
until something actually changes.
"""
import json
import logging
from datetime import datetime, timedelta, timezone

from . import llm
from . import state_machine as sm
from .config import TENANTS
from .db import connect, money, parse_ts

logger = logging.getLogger(__name__)
_cache: dict[str, dict] = {}
AI_TIMEOUT_SECONDS = 10

SYSTEM_PROMPT = """You are an operations analyst inside a customer-support console for an online shop.
Write for a busy support lead. Use ONLY the FACTS given. Never invent numbers, amounts, IDs or times.
Return a single JSON object and nothing else:
{"summary": ["<line 1: what is happening, max 20 words>", "<line 2: what to do next, max 20 words>"],
 "tips": ["<short, specific, actionable tip>", "... at most 3 tips, each max 18 words"]}
Plain text, no markdown, no emojis."""


def _ago(ts: str | None) -> str:
    if not ts:
        return "unknown time"
    minutes = int((datetime.now(timezone.utc) - parse_ts(ts)).total_seconds() // 60)
    if minutes < 1:
        return "under a minute"
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60} min"


# ---- Incident brief ----------------------------------------------------------------------------

def incident_brief(incident: dict) -> dict:
    cfg = TENANTS[incident["tenant_id"]]
    facts = _incident_facts(incident, cfg)
    rules = _incident_rules(incident, cfg, facts)
    key = "inc:" + incident["id"]
    fingerprint = f'{incident["state"]}|{incident.get("updated_at")}|{facts["similar_last_hour"]}'
    return _with_ai(key, fingerprint, facts, rules)


def _incident_facts(inc: dict, cfg: dict) -> dict:
    ev = inc.get("evidence") or {}
    outcome = inc.get("outcome") or {}
    decision = inc.get("policy_decision") or {}
    hour_ago = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
    with connect() as conn:
        similar = conn.execute(
            """SELECT COUNT(*) FROM incidents WHERE tenant_id=? AND type=? AND id!=? AND created_at >= ?""",
            (inc["tenant_id"], inc["type"], inc["id"], hour_ago),
        ).fetchone()[0]
    return {
        "incident_id": inc["id"], "type": inc["type"], "state": inc["state"],
        "transaction_ref": inc.get("transaction_ref"), "order_ref": inc.get("order_ref"),
        "amount": money(inc.get("amount"), ev.get("currency")) if inc.get("amount") is not None else None,
        "grace_period_seconds": ev.get("grace_period_seconds") or cfg["grace_period_seconds"],
        "provider_verified": ev.get("provider_verified_status"),
        "policy_decision": decision.get("decision"), "policy_reasons": decision.get("reasons"),
        "escalation_limit": money(cfg["escalate_above_amount"]),
        "waiting_for": _ago(inc.get("updated_at")) if inc["state"] == sm.AWAITING_APPROVAL else None,
        "refund_id": outcome.get("refund_id"), "duplicate_transactions": ev.get("transaction_refs"),
        "customer_message": ev.get("customer_message"),
        "similar_last_hour": similar,
    }


def _incident_rules(inc: dict, cfg: dict, f: dict) -> dict:
    state, t = inc["state"], inc["type"]
    if t == "DUPLICATE_PAYMENT":
        first = f"Order {f['order_ref']} was charged twice; {f['transaction_ref']} ({f['amount']}) looks like the duplicate."
    elif t == "CUSTOMER_REPORTED":
        first = "A customer reported a problem that no system event explains yet."
    else:
        first = (f"Payment {f['transaction_ref']} ({f['amount']}) was captured, but no order existed "
                 f"after the {f['grace_period_seconds']}s grace period.")
    second = {
        sm.AWAITING_APPROVAL: "A mock refund is prepared and verified; approve it, or escalate if the order may still arrive.",
        sm.ESCALATED: "Policy routed this to the human team; review the evidence before contacting the customer.",
        sm.RESOLVED: f"Resolved: refund {f['refund_id']} was verified and the customer can be told.",
        sm.DISMISSED: "Closed safely: the order appeared before any refund, so no money moved.",
        sm.VERIFICATION_PENDING: "Waiting for the payment provider to confirm; no action until it answers.",
        sm.ACTION_EXECUTED: "The refund ran; waiting to confirm it settled.",
        sm.DETECTED: "Being verified with the payment provider now.",
    }.get(state, "Review the evidence and decide the next step.")
    if t == "CUSTOMER_REPORTED" and state == sm.ESCALATED:
        second = "Check the customer's payment records manually, then reply with what you find."

    tips = []
    if state == sm.AWAITING_APPROVAL and f["waiting_for"]:
        tips.append(f"Waiting {f['waiting_for']} for approval; the customer has been charged with no order.")
    if f["similar_last_hour"] >= 1:
        tips.append(f"{f['similar_last_hour']} similar incident(s) in the last hour: check for a systemic cause.")
    if t == "ORDER_NOT_CREATED_AFTER_PAYMENT" and state != sm.DISMISSED:
        tips.append("No error was logged: inspect the order service's database writes around this time.")
    if t == "DUPLICATE_PAYMENT":
        tips.append("Duplicate charges often come from double-submitted checkouts: disable the pay button after one click.")
    if state == sm.ESCALATED and any("limit" in r for r in (f["policy_reasons"] or [])):
        tips.append(f"Amount is above the {f['escalation_limit']} limit, so payments ops must handle it.")
    if state == sm.VERIFICATION_PENDING:
        tips.append("Check the payment provider's status page before retrying.")
    return {"summary": [first, second], "tips": tips[:3]}


# ---- Workspace brief ---------------------------------------------------------------------------

def workspace_brief(tenant_id: str) -> dict:
    facts = _workspace_facts(tenant_id)
    rules = _workspace_rules(facts)
    fingerprint = json.dumps({k: v for k, v in facts.items() if k != "oldest_waiting_for"}, sort_keys=True, default=str)
    return _with_ai("ws:" + tenant_id, fingerprint, facts, rules)


def _workspace_facts(tenant_id: str) -> dict:
    with connect() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT id, type, state, amount, updated_at, evidence FROM incidents WHERE tenant_id=?", (tenant_id,))]
        events = conn.execute("SELECT COUNT(*) FROM events WHERE tenant_id=?", (tenant_id,)).fetchone()[0]
    open_rows = [r for r in rows if r["state"] in sm.OPEN_STATES]
    waiting = sorted((r for r in rows if r["state"] == sm.AWAITING_APPROVAL), key=lambda r: r["updated_at"])
    at_risk = sum(r["amount"] or 0 for r in open_rows if r["type"] != "CUSTOMER_REPORTED")
    by_type: dict[str, int] = {}
    for r in open_rows:
        by_type[r["type"]] = by_type.get(r["type"], 0) + 1
    return {
        "events_reconciled": events, "total_incidents": len(rows), "open": len(open_rows),
        "awaiting_approval": len(waiting), "escalated": sum(r["state"] == sm.ESCALATED for r in rows),
        "resolved": sum(r["state"] == sm.RESOLVED for r in rows),
        "parked_provider_down": sum(r["state"] == sm.VERIFICATION_PENDING for r in rows),
        "money_at_risk": money(at_risk), "open_by_type": by_type,
        "oldest_waiting_id": waiting[0]["id"] if waiting else None,
        "oldest_waiting_for": _ago(waiting[0]["updated_at"]) if waiting else None,
    }


def _workspace_rules(f: dict) -> dict:
    if not f["total_incidents"]:
        return {"summary": [f"{f['events_reconciled']} events reconciled; every confirmed payment has a matching order.",
                            "Nothing needs attention right now."],
                "tips": ["Simulate a skipped order in Demo controls to see detection in action."]}
    if f["open"]:
        first = f"{f['open']} open incident(s) with {f['money_at_risk']} of customer money unresolved."
    else:
        first = f"All {f['total_incidents']} incident(s) are closed; {f['resolved']} resolved."
    second = (f"{f['awaiting_approval']} waiting for approval, {f['escalated']} escalated, {f['resolved']} resolved "
              f"from {f['events_reconciled']} events.")
    tips = []
    if f["oldest_waiting_id"]:
        tips.append(f"Review {f['oldest_waiting_id']} first: it has waited {f['oldest_waiting_for']}.")
    missing = f["open_by_type"].get("ORDER_NOT_CREATED_AFTER_PAYMENT", 0)
    if missing >= 2:
        tips.append(f"{missing} paid orders are missing: check the order service's database writes.")
    if f["open_by_type"].get("DUPLICATE_PAYMENT"):
        tips.append("Duplicate charges detected: check checkout for double submissions.")
    if f["parked_provider_down"]:
        tips.append(f"{f['parked_provider_down']} case(s) parked: the payment provider is not answering.")
    if f["escalated"] and len(tips) < 3:
        tips.append(f"{f['escalated']} case(s) need the human team's review.")
    return {"summary": [first, second], "tips": tips[:3]}


# ---- AI layer ----------------------------------------------------------------------------------

def _with_ai(key: str, fingerprint: str, facts: dict, rules: dict) -> dict:
    cached = _cache.get(key)
    if cached and cached["fingerprint"] == fingerprint:
        return cached["brief"]
    brief = {**rules, "engine": "rules"}
    if llm.enabled():
        try:
            brief = {**_ai(facts, rules), "engine": "llm", "model": llm.status()["model"]}
        except Exception as exc:
            logger.warning("AI insight failed (%s); using rules", type(exc).__name__)
            brief["fallback_used"] = True
    if len(_cache) > 500:
        _cache.clear()
    _cache[key] = {"fingerprint": fingerprint, "brief": brief}
    return brief


def _ai(facts: dict, rules: dict) -> dict:
    facts_text = json.dumps({"facts": facts, "rule_based_draft": rules}, ensure_ascii=False, default=str)
    raw = llm.chat([{"role": "user", "content": f"FACTS:\n{facts_text}"}], system=SYSTEM_PROMPT,
                   max_tokens=500, json_mode=True, timeout=AI_TIMEOUT_SECONDS)
    data = llm.extract_json(raw)
    summary = [str(line).strip() for line in data.get("summary", []) if str(line).strip()][:2]
    tips = [str(t).strip() for t in data.get("tips", []) if str(t).strip()][:3]
    if len(summary) != 2 or any(len(s) > 220 for s in summary + tips):
        raise llm.LLMError("insight had the wrong shape")
    if llm.ungrounded_tokens(" ".join(summary + tips), facts_text):
        raise llm.LLMError("insight mentioned facts that are not in the data")
    return {"summary": summary, "tips": tips}
