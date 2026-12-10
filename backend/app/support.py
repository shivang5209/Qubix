"""Customer-facing support query path (the SA02 'chatbot' requirement).

Understand query -> find existing case for this customer -> answer from case + knowledge
base -> if nothing is known, open a CUSTOMER_REPORTED case and escalate to a human.
"""
import json
import logging
import uuid

from . import knowledge, llm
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
    sm.ESCALATED: "your case is queued for human review",
    sm.ACTION_EXECUTED: "a fix has been applied and we are confirming it",
    sm.RESOLVED: "it has been resolved",
    sm.DISMISSED: "our checks show your order is in place",
}


GREETINGS = ("hi", "hii", "hello", "hey", "hola", "namaste", "good morning", "good afternoon",
             "good evening", "thanks", "thank you", "ok", "okay")
FAQ_WORDS = ("policy", "how long", "how many days", "how does", "how do", "what is", "what are",
             "timeline", "usually take")
PERSONAL = ("my ", "i ", "i'm", "me ", "mine", "deducted", "charged", "i've", "where is")

GREETING_REPLY = ("Hi! I'm Qubix Assistant. I can check a payment or order, explain our refund policy, "
                  "or connect you with a person. What can I help with?")


def classify(message: str) -> str:
    text = " " + message.lower().strip(" ?!.") + " "
    bare = text.strip()
    if bare in GREETINGS or (len(bare.split()) <= 3 and bare.split()[0] in GREETINGS if bare else False):
        return "greeting"
    if any(w in text for w in FAQ_WORDS) and not any(w in text for w in PERSONAL):
        return "faq"  # a general question: answer it, don't open a case
    for intent in ("human", "refund_status", "missing_order"):
        if any(word in text for word in INTENTS[intent]):
            return intent
    return "general"


def _rules_answer(tenant_id: str, customer_ref: str, message: str) -> dict:
    intent = classify(message)
    kb = knowledge.search(message, k=2)
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM incidents WHERE tenant_id=? AND customer_ref=? ORDER BY created_at DESC LIMIT 1",
            (tenant_id, customer_ref),
        ).fetchone()
    incident = row_to_incident(row) if row else None

    # Honour explicit handoff requests, including requests after a closed case.
    if incident and intent == "human":
        from .actions import ActionError, escalate

        if incident["state"] in sm.OPEN_STATES:
            if incident["state"] != sm.ESCALATED:
                try:
                    incident = escalate(incident["id"], f"customer:{customer_ref}",
                                        "Customer requested human support")
                except ActionError:
                    # A concurrent action may have closed the case. Open a new
                    # handoff below rather than claiming escalation succeeded.
                    incident = None
            if incident:
                with connect() as conn:
                    audit(conn, incident["id"], f"customer:{customer_ref}", "human_requested",
                          {"message": message})
                return {"reply": "Your case is queued for human review. No response time is guaranteed in this demo.",
                        "intent": intent, "case_id": incident["id"], "case_state": incident["state"],
                        "proactively_detected": incident["type"] != "CUSTOMER_REPORTED", "kb_sources": kb}
        incident = None

    if intent == "greeting":
        return {"reply": GREETING_REPLY, "intent": intent, "case_id": None, "case_state": None,
                "proactively_detected": False, "kb_sources": []}

    if incident and intent not in ("general", "faq"):
        outcome = incident.get("outcome") or {}
        if outcome.get("customer_message"):
            reply = "Thanks for reaching out. " + outcome["customer_message"]
        else:
            about = f"your payment {incident['transaction_ref']}" if incident.get("transaction_ref") else "your request"
            reply = f"Thanks for reaching out. About {about}: {STATE_TEXT[incident['state']]}."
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
        return {"reply": f"{answer} I've opened case {case_id} and queued it for human review. No response time is guaranteed in this demo.".strip(),
                "intent": intent, "case_id": case_id, "case_state": sm.ESCALATED,
                "proactively_detected": False, "kb_sources": kb}

    answer = kb[0]["text"] if kb else ("I can help with payments, orders and refunds. Could you tell me a bit more "
                                       "about what happened?")
    return {"reply": answer, "intent": intent, "case_id": None, "case_state": None,
            "proactively_detected": False, "kb_sources": kb}


# ---- Optional AI reply layer --------------------------------------------------------------
logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are Qubix Assistant, the customer-support chat for Demo Shop.
Write the reply to the customer using ONLY the FACTS provided.
Rules:
- Never invent or change amounts, references, refund IDs, dates or timelines. Use only those in FACTS.
- Never promise a refund or any action that FACTS do not already state. You cannot perform actions yourself.
- Never ask for card numbers, CVV, OTPs, passwords or bank details.
- If FACTS do not answer the question, say so briefly and ask one short clarifying question,
  or, if case_state is "escalated", say a person from the team will review it.
- If the case was detected automatically, you may say we noticed the problem before they contacted us.
- Be warm and direct. Reply in the customer's language. At most 3 short sentences. Plain text, no markdown."""


def handle_query(tenant_id: str, customer_ref: str, message: str, history: list[dict] | None = None) -> dict:
    """Rules decide what happens (case lookup, escalation). The optional LLM only words the reply."""
    result = _rules_answer(tenant_id, customer_ref, message)
    result["engine"] = "rules"
    if not llm.enabled():
        return result
    facts = _facts(tenant_id, result)
    try:
        convo = [{"role": t["role"], "content": t["content"][:1000]} for t in (history or [])[-6:]]
        convo.append({"role": "user", "content": f"FACTS:\n{facts}\n\nCUSTOMER MESSAGE:\n{message}"})
        reply = llm.chat(convo, system=SYSTEM_PROMPT, max_tokens=600).strip()
        if not reply or len(reply) > 900:
            raise llm.LLMError("reply empty or too long")
        bad = llm.ungrounded_tokens(reply, facts + " " + message)
        if bad:
            raise llm.LLMError("reply mentioned details not in the facts")
        result.update({"reply": reply, "engine": "llm", "model": llm.status()["model"], "fallback_used": False})
    except Exception as exc:
        logger.warning("AI chat reply failed (%s); using rules reply", type(exc).__name__)
        result.update({"fallback_used": True,
                       "fallback_reason": "AI reply unavailable or failed a safety check; the standard reply was used."})
    return result


def _facts(tenant_id: str, result: dict) -> str:
    facts = {
        "intent": result.get("intent"),
        "case_id": result.get("case_id"),
        "case_state": result.get("case_state"),
        "case_state_meaning": STATE_TEXT.get(result.get("case_state")),
        "detected_before_customer_contacted_us": result.get("proactively_detected"),
        "standard_reply": result.get("reply"),
        "knowledge_base": [f'{h["section"]}: {h["text"]}' for h in result.get("kb_sources") or []],
    }
    if result.get("case_id"):
        with connect() as conn:
            row = conn.execute("SELECT * FROM incidents WHERE id=? AND tenant_id=?",
                               (result["case_id"], tenant_id)).fetchone()
        if row:
            inc = row_to_incident(row)
            facts.update({"issue_type": inc["type"], "transaction_ref": inc.get("transaction_ref"),
                          "amount": inc.get("amount"), "currency": (inc.get("evidence") or {}).get("currency"),
                          "outcome": inc.get("outcome")})
    facts["note"] = "Demo system: payments and refunds are simulated; no real money moves."
    return json.dumps(facts, ensure_ascii=False, default=str)
