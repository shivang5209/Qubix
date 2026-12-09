# Architecture

## SA02 alignment

| SA02 asks for… | Where it lives in this MVP |
|---|---|
| Understand customer queries | `POST /support/query` → intent classification (`backend/app/support.py`) |
| Retrieve information | Knowledge base search over company policy/FAQ (`knowledge.py`) + case lookup by customer |
| Resolve common issues | Policy-gated, idempotent mock refund (`actions.py`) |
| Escalate complex cases | Policy engine escalates high-value / low-confidence / unknown cases with evidence (`policy.py`) |
| **Our extension: proactive** | Reconciler finds silent failures *before* the customer complains (`detection.py`) |

## System flow

```mermaid
flowchart TD
    A[Shop: payment + order services<br/><i>mocked</i>] -->|JSON events, X-API-Key| B[POST /events]
    B --> C[Validate allowlisted schema<br/>Authenticate tenant<br/>Dedupe by event_id]
    C --> D[(SQLite: events, payments, orders)]
    D --> E[Reconciler every 5s<br/>deterministic rules]
    E -->|payment ok + no order after grace| F[Open incident once]
    F --> G{Re-verify with payment provider<br/><i>mock gateway</i>}
    G -->|unreachable| H[verification_pending]
    G -->|not succeeded| I[dismissed]
    G -->|succeeded| J[Agent: explain + recommend<br/>from allowlist, cites policy]
    J --> K{Company policy gate}
    K -->|over limit / low confidence| L[escalated to human]
    K -->|refund| M[awaiting_approval]
    M -->|human approves| N[Re-check order + provider<br/>claim idempotency key<br/>mock refund]
    N --> O[Verify refund settled]
    O --> P[resolved + customer message + audit]
    Q[Customer: 'money deducted,<br/>where is my order?'] --> R[POST /support/query]
    R -->|finds existing case| P
    R -->|no signal| L
```

## Components

| File | Responsibility |
|---|---|
| `backend/app/main.py` | FastAPI routes, auth dependency, background detection loop |
| `backend/app/schemas.py` | Event and request contracts (`extra="forbid"` blocks unexpected fields) |
| `backend/app/ingest.py` | Idempotent ingestion; order-aware payment state (late failure never overrides success) |
| `backend/app/detection.py` | Reconciliation rules, incident creation, provider re-verification, analysis + policy |
| `backend/app/agent.py` | Explanation + recommended action. Rules engine by default; optional LLM with validation and fallback |
| `backend/app/policy.py` | Per-company deterministic gate: escalate / require approval / auto-execute |
| `backend/app/actions.py` | Approve / escalate; verify-before-act; idempotent mock refund; outcome verification |
| `backend/app/support.py` | Customer query path: intent, case lookup, KB answer, new case + escalation |
| `backend/app/gateway.py` | **Mock** payment provider (status lookup, refunds, up/down switch) |
| `backend/app/state_machine.py` | Allowed incident state transitions |
| `backend/app/config.py` | Tenant policy: grace period, allowed actions, approval gates, limits |
| `backend/knowledge/*.md` | Sample company refund policy + FAQ |
| `backend/app/static/index.html` | Operator console for the demo |

## Design principles (from research, implemented)

| Principle | How it's enforced |
|---|---|
| Deterministic detection first | SQL reconciliation rules open incidents; the LLM never decides that something failed |
| LLM out of money decisions | Agent output limited to an allowlist; policy engine + human approval decide; all refunds are mocked |
| Verify before acting | `actions.execute_action` re-reads order and provider state immediately before the refund |
| Idempotency | `events.event_id` PK, `UNIQUE(tenant, type, transaction_ref)` on incidents, `actions.idempotency_key` PK |
| Don't assume on uncertainty | Provider unreachable → `verification_pending`, re-checked automatically when it recovers |
| Minimal data | Allowlisted event fields only; card numbers, OTPs, etc. are rejected with HTTP 422 |
| Auditability | Every detection, analysis, policy decision, approval, action and state change is in `audit_log` |
| Company control | All thresholds and allowed actions are per-tenant config |
