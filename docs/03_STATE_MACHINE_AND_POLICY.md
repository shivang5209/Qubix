# Incident State Machine and Policy Gates

## States

```mermaid
stateDiagram-v2
    [*] --> detected: rule fires
    detected --> verification_pending: provider unreachable
    verification_pending --> detected: provider back, re-verify
    detected --> dismissed: provider says payment not succeeded
    detected --> escalated: policy = escalate
    detected --> awaiting_approval: policy = require_approval
    detected --> action_executed: policy = auto_execute
    awaiting_approval --> action_executed: human approves + re-checks pass
    awaiting_approval --> dismissed: order appeared before action (race)
    awaiting_approval --> escalated: human escalates
    awaiting_approval --> verification_pending: provider down at execution
    action_executed --> resolved: refund verified settled
    escalated --> resolved: human resolves
    resolved --> [*]
    dismissed --> [*]
```

Transitions are enforced in `backend/app/state_machine.py`; an invalid move raises an error, and every move is written to the audit log with the actor.

## Policy gate (per company, `backend/app/config.py`)

Evaluated in this order; first match wins:

| # | Condition | Decision |
|---|---|---|
| 1 | Agent recommends `escalate` | **escalate** |
| 2 | Action not in `allowed_actions` | **escalate** |
| 3 | `amount > escalate_above_amount` (demo: 5000) | **escalate** |
| 4 | `confidence < min_confidence` (demo: 0.7) | **escalate** |
| 5 | Action in `approval_required_for` (demo: `mock_refund`) | **require_approval** |
| 6 | Otherwise | **auto_execute** (mock only) |

## Execution safeguards (on approve)

1. State must be `awaiting_approval` (second click → HTTP 409).
2. Re-read the order table: if the order now exists → `dismissed`, no refund.
3. Re-read the provider: unreachable → `verification_pending`; not succeeded → `dismissed`.
4. Insert `actions.idempotency_key = "{incident}:{action}"` (primary key). If it already exists, nothing runs.
5. Call the **mock** refund with the same idempotency key.
6. Read the refund status back; only `settled` moves the incident to `resolved`.

## Who decides what

| Decision | Made by |
|---|---|
| Something is wrong | Deterministic rule |
| Payment really succeeded | Payment provider (mock) |
| What happened, in words; which action fits | Agent (rules or LLM), restricted to allowlist |
| Whether the action may run | Company policy + human approver |
| Whether it worked | Provider read-back |
