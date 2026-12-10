"""Agent analysis: explain the incident and recommend ONE action from an allowlist.

The agent only *recommends*. It never executes anything and never decides whether
money moves: the policy engine and a human approver do that.

Two modes:
- rules (default): deterministic templates, always available, used in tests and demo.
- llm (optional): if ANTHROPIC_API_KEY is set, an LLM writes the explanation; its output
  is validated against the allowlist and falls back to rules on any error.
"""
import json
import logging

from . import knowledge, llm
from .llm import compact
from .db import money

logger = logging.getLogger(__name__)

INCIDENT_QUERIES = {
    "ORDER_NOT_CREATED_AFTER_PAYMENT": "payment captured but order not created refund",
    "DUPLICATE_PAYMENT": "duplicate payment refund",
    "CUSTOMER_REPORTED": "money deducted no order talk to a human",
}


def analyze(incident: dict, tenant_cfg: dict) -> dict:
    kb_hits = knowledge.search(INCIDENT_QUERIES.get(incident["type"], incident["type"]), k=2)
    result = _rules(incident, kb_hits)
    result["fallback_used"] = False
    if llm.enabled("analysis"):
        try:
            result.update(_llm(incident, kb_hits, tenant_cfg))
        except Exception as exc:
            # Never expose API errors, evidence, or credentials to the client.
            logger.warning("LLM analysis failed (%s); using rules", type(exc).__name__)
            result["fallback_used"] = True
            result["fallback_reason"] = "AI analysis unavailable or invalid; deterministic rules were used."
    result["policy_sources"] = [f'{h["doc"]} § {h["section"]}' for h in kb_hits]
    return result


def _rules(incident: dict, kb_hits: list[dict]) -> dict:
    ev = incident.get("evidence") or {}
    amount = incident.get("amount")
    t = incident["type"]
    if t == "ORDER_NOT_CREATED_AFTER_PAYMENT":
        return {
            "explanation": (
                f"Payment {incident['transaction_ref']} of {money(amount, ev.get('currency'))} was confirmed by the "
                f"payment provider, but no order was created within the {ev.get('grace_period_seconds')}s grace "
                "period. No error was reported, so this is a silent failure in order creation. "
                "The customer has been charged and has no order."
            ),
            "recommended_action": "mock_refund",
            "confidence": 0.9,
            "engine": "rules",
        }
    if t == "DUPLICATE_PAYMENT":
        return {
            "explanation": (
                f"Order {incident.get('order_ref')} has more than one successful payment: "
                f"{', '.join(ev.get('transaction_refs', []))}. The later transaction "
                f"{incident['transaction_ref']} looks like a duplicate charge."
            ),
            "recommended_action": "mock_refund",
            "confidence": 0.85,
            "engine": "rules",
        }
    return {
        "explanation": "Customer reported a problem that is not visible in system events. A human should review it.",
        "recommended_action": "escalate",
        "confidence": 0.5,
        "engine": "rules",
    }


def _llm(incident: dict, kb_hits: list[dict], tenant_cfg: dict) -> dict:
    """Optional provider call; analyze handles failures and records fallback."""
    allowed = tenant_cfg["allowed_actions"] + ["escalate"]
    system = ("You are a customer-support incident analyst. Use ONLY the evidence and policy given. "
              "Reply with a single JSON object and nothing else.")
    prompt = (
        f"Evidence: {compact({k: incident.get(k) for k in ('type', 'transaction_ref', 'order_ref', 'amount', 'evidence')})}\n"
        f"Policy: {compact([{'section': h['section'], 'text': h['text'][:300]} for h in kb_hits])}\n"
        f"Return JSON: {{\"explanation\": string (max 3 sentences), "
        f"\"recommended_action\": one of {allowed}, \"confidence\": number 0-1}}"
    )
    data = llm.extract_json(llm.chat([{"role": "user", "content": prompt}], system=system, json_mode=True,
                                     max_tokens=220, feature="analysis"))
    if data.get("recommended_action") not in allowed:
        raise ValueError("unsupported recommended action")
    return {
        "explanation": str(data["explanation"])[:800],
        "recommended_action": data["recommended_action"],
        "confidence": max(0.0, min(1.0, float(data["confidence"]))),
        "engine": "llm",
        "model": llm.status()["model"],
    }
