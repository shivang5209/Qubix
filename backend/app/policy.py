"""Company-controlled policy gate. Deterministic: same input, same decision.

Decisions:
- escalate          -> a human team owns the incident, no automated action
- require_approval  -> action is prepared; a human must click Approve
- auto_execute      -> allowed to run without a click (only non-financial mock actions)
"""


def decide(tenant_cfg: dict, incident: dict, analysis: dict) -> dict:
    action = analysis.get("recommended_action")
    amount = incident.get("amount") or 0
    reasons: list[str] = []

    if action == "escalate":
        reasons.append("agent recommended human review")
        return {"decision": "escalate", "action": None, "reasons": reasons}
    if action not in tenant_cfg["allowed_actions"]:
        reasons.append(f"action '{action}' is not allowed for this company")
        return {"decision": "escalate", "action": None, "reasons": reasons}
    if amount > tenant_cfg["escalate_above_amount"]:
        reasons.append(f"amount {amount} is above the escalation limit {tenant_cfg['escalate_above_amount']}")
        return {"decision": "escalate", "action": action, "reasons": reasons}
    if analysis.get("confidence", 0) < tenant_cfg["min_confidence"]:
        reasons.append(f"confidence {analysis.get('confidence')} below {tenant_cfg['min_confidence']}")
        return {"decision": "escalate", "action": action, "reasons": reasons}
    if action in tenant_cfg["approval_required_for"]:
        reasons.append(f"company policy requires approval for '{action}'")
        return {"decision": "require_approval", "action": action, "reasons": reasons}
    reasons.append(f"'{action}' is allowed without approval")
    return {"decision": "auto_execute", "action": action, "reasons": reasons}
