"""Incident lifecycle. Every transition is checked here and written to the audit log.

    detected ──► verification_pending ──► (re-verified) ──► detected
        │
        ▼ (agent analysis + policy)
    awaiting_approval ──approve──► action_executed ──verify──► resolved
        │                 │
        │                 └──(order appeared on re-check)──► dismissed
        ▼
    escalated (human team owns it) ──► resolved
"""

DETECTED = "detected"
VERIFICATION_PENDING = "verification_pending"
AWAITING_APPROVAL = "awaiting_approval"
ESCALATED = "escalated"
ACTION_EXECUTED = "action_executed"
RESOLVED = "resolved"
DISMISSED = "dismissed"

TRANSITIONS: dict[str, set[str]] = {
    DETECTED: {AWAITING_APPROVAL, ESCALATED, ACTION_EXECUTED, VERIFICATION_PENDING, DISMISSED},
    VERIFICATION_PENDING: {DETECTED, AWAITING_APPROVAL, ESCALATED, DISMISSED},
    AWAITING_APPROVAL: {ACTION_EXECUTED, ESCALATED, DISMISSED, VERIFICATION_PENDING},
    ACTION_EXECUTED: {RESOLVED, ESCALATED},
    ESCALATED: {RESOLVED, DISMISSED},
    RESOLVED: set(),
    DISMISSED: set(),
}

OPEN_STATES = {DETECTED, VERIFICATION_PENDING, AWAITING_APPROVAL, ESCALATED, ACTION_EXECUTED}


class InvalidTransition(Exception):
    pass


def check(current: str, new: str) -> None:
    if new not in TRANSITIONS.get(current, set()):
        raise InvalidTransition(f"cannot move incident from '{current}' to '{new}'")
