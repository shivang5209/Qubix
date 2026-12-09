"""Customer-facing support query path (the SA02 'chatbot' requirement).

Understand query -> find existing case for this customer -> answer from case + knowledge
base -> if nothing is known, open a CUSTOMER_REPORTED case and escalate to a human.
"""
import json
import uuid

from . import knowledge
from . import state_machine as sm
from .db import audit, connect, now_iso, row_to_incident

INTENTS = {
    "missing_order": ("deducted", "charged", "paid", "money", "order", "payment"),
    "refund_status": ("refund", "refunded", "money back"),
    "human": ("human", "agent", "person", "call me"),
}

STATE_TEXT = {
    sm.DETECTED: "we spotted this problem automatically and are checking it now",
    sm.VERIFICATION_PENDING: "we are confirming the payment status with the payment provider",
    sm.AWAITING_APPROVAL: "we found the problem and a refund is waiting for our support lead's approval",
    sm.ESCALATED: "a member of our support team is handling it and will contact you within 24 hours",
    sm.ACTION_EXECUTED: "a fix has been applied and we are confirming it",
    sm.RESOLVED: "it has been resolved",
    sm.DISMISSED: "our checks show your order is in place",
}


def classify(message: str) -> str:
    text = message.lower()
    for intent in ("human", "refund_status", "missing_order"):
        if any(word in text for word in INTENTS[intent]):
            return intent
    return "general"


def handle_query(tenant_id: str, customer_ref: str, message: str) -> dict:
    intent = classify(message)
    kb = knowledge.search(message, k=2)
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM incidents WHERE tenant_id=? AND customer_ref=? ORDER BY created_at DESC LIMIT 1",
            (tenant_id, customer_ref),
        ).fetchone()
    incident = row_to_incident(row) if row else None

    if incident and intent != "general":
        reply = f"Thanks for reaching out. About payment {incident['transaction_ref'] or ''}: {STATE_TEXT[incident['state']]}."
        if incident.get("outcome") and incident["outcome"].get("customer_message"):
            reply += " " + incident["outcome"]["customer_message"]
        with connect() as conn:
            audit(conn, incident["id"], f"customer:{customer_ref}", "customer_query_matched", {"message": message})
        return {"reply": reply, "intent": intent, "case_id": incident["id"], "case_state": incident["state"],
                "proactively_detected": incident["type"] != "CUSTOMER_REPORTED", "kb_sources": kb}

    if intent in ("missing_order", "refund_status", "human"):
        case_id = f"inc_{uuid.uuid4().hex[:8]}"
        ts = now_iso()
        with connect() as conn:
            conn.execute(
                """INSERT INTO incidents (id, tenant_id, type, severity, state, customer_ref, summary, evidence,
                   analysis, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (case_id, tenant_id, "CUSTOMER_REPORTED", "medium", sm.ESCALATED, customer_ref,
                 "Customer reported issue", json.dumps({"customer_message": message, "intent": intent}),
                 json.dumps({"explanation": "No matching system signal. Routed to a human with the customer's message.",
                             "recommended_action": "escalate", "engine": "rules"}), ts, ts),
            )
            audit(conn, case_id, f"customer:{customer_ref}", "case_opened_from_query", {"message": message})
        answer = kb[0]["text"] if kb else ""
        return {"reply": f"{answer} I've opened case {case_id} and our team will contact you within 24 hours.".strip(),
                "intent": intent, "case_id": case_id, "case_state": sm.ESCALATED,
                "proactively_detected": False, "kb_sources": kb}

    answer = kb[0]["text"] if kb else "Could you tell me a bit more about the problem with your order or payment?"
    return {"reply": answer, "intent": intent, "case_id": None, "case_state": None,
            "proactively_detected": False, "kb_sources": kb}
