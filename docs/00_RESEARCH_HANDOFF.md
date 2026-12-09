# SA02 — Proactive Agentic Customer Support

**Project:** Spectrum Hackathon — Smart Automation & Agentic AI  
**Document type:** Research discussion + MVP implementation handoff  
**Prepared:** 9 December 2026  
**Status:** Concept developed; MVP not yet implemented or validated

## 1. Official problem statement

**SA02 — Intelligent Customer Support Automation**

> Develop an AI chatbot capable of understanding customer queries, retrieving information, resolving common issues and escalating complex cases.

Source: `spectrum-problem-statements (1).pdf`, page 1, SA02.

**Important scope note:** Our proactive incident-detection/API approach is a proposed extension of this brief, not wording from the organizers. To demonstrate direct alignment with SA02, retain a customer-facing support query path alongside proactive detection, knowledge retrieval, resolution, and human escalation.

## 2. Ground-level problem and first-principles findings

### The observed workflow problem

Customers usually see a *symptom* (e.g., money deducted but order missing); company systems hold complementary technical and business evidence (logs, payment status, order state, timestamps). Traditional support often requires the customer to report the issue, repeat information, and wait for an agent to connect these records.

### Discussion conclusions

1. Not every real-world edge case is anticipated during development.
2. Customer-visible symptoms and internal system data must be combined.
3. Some problems are resolvable through existing APIs; architectural defects may require developer intervention.
4. We want **proactive detection**, before a customer complains, wherever possible.
5. Error logs alone are insufficient: systems may fail *silently* when expected business outcomes do not occur.
6. Each adopting company should set its own policies, allowed APIs, workflow rules, and human-approval boundaries.
7. Telemetry should be selective: send the minimum context required for the incident, not wholesale sensitive logs.
8. Time-critical or high-impact cases require prompt detection and triage; less urgent issues may be processed asynchronously.
9. Beyond incident resolution, the agent may recommend preventive engineering improvements. Automatic code changes were *not* agreed upon.

**Core hypothesis (not yet validated with customers):** A company would benefit from a configurable incident-resolution layer that detects customer-impacting failures, investigates them, and either executes safe authorized workflows or escalates with useful evidence.

## 3. Proposed product abstraction

**Working description:** An API-first, configurable agentic customer support platform with an optional lightweight SDK.

```text
Host app / payment provider / order service
           |
   Events, webhooks, or SDK
           |
 Validate -> authenticate -> sanitize -> correlate
           |
   Incident detection / rule engine
           |
   Context retrieval (minimal, authorized)
           |
  Agent analysis + company policy checks
           |
    +----------------+------------------+
    |                |                  |
 No issue/close   Safe action       Escalate to human
    |                |                  |
    +----------------+------------------+
                     |
         Outcome verification + audit
                     |
      Customer notification / dashboard
```

**Clarification:** A webhook is an event delivery mechanism; the REST API receives events and provides case/status endpoints; an SDK is a convenient client library that instruments an app and calls these APIs. We do not need to build all three at full production depth for the hackathon.

## 4. Primary MVP scenario: payment succeeded, order missing

**Illustrative flow:**

1. Mock payment service emits `payment.succeeded` with a transaction reference.
2. Mock order service has no matching order (simulated silent failure).
3. After a **configurable grace period** (example: 2 minutes, not a universal rule), detection reconciles payment and order states.
4. Open an incident if payment is confirmed but the order is still absent.
5. Fetch approved contextual records and company refund/fulfillment policy.
6. Agent explains the anomaly and recommends a resolution.
7. Policy engine decides whether a safe action can proceed or whether to require approval / escalate.
8. Verify the final outcome and log the action. Notify the customer if appropriate.

**Safety constraint:** Never infer from an error log alone that money was transferred. Verify authoritative payment state using the relevant gateway/provider. Do not trigger a real refund unless the business has explicitly authorized it, the API is available, and duplicate-action safeguards pass. For the hackathon, use a **mock refund** or approval-required action.

### Other useful test scenarios

| Scenario | Expected handling |
|---|---|
| Payment fails; retry later succeeds | Reconcile; do not create a false incident |
| Payment succeeds, order never created | Flag silent failure; investigate and offer policy-compliant action |
| Duplicate payment | Correlate transactions; avoid duplicate refund |
| Refund initiated but not settled | Check refund state, not merely the initiation response |
| Payment and order confirmation race | Recheck current state before action |
| Provider webhook arrives twice / out of order | Idempotent event ingestion, ordering-aware state checks |
| Gateway unreachable | Mark `verification_pending`; do not assume failure/success |
| Customer reports an issue not in telemetry | Capture complaint, search knowledge/context, create case |
| System architecture bug | Escalate with evidence to developer/support team |

Other later verticals (not MVP): delivery mismatches, account access, service outages, warranty and cancellation requests.

## 5. Minimum event data and privacy

Start with a small, documented event contract:

```json
{
  "event_id": "evt_demo_001",
  "event_type": "payment.succeeded",
  "occurred_at": "2026-12-09T13:00:00Z",
  "tenant_id": "demo_shop",
  "transaction_ref": "txn_demo_123",
  "order_ref": "order_demo_456",
  "customer_ref": "cust_demo_789",
  "provider_status": "success",
  "error_code": null,
  "duration_ms": 850,
  "correlation_id": "corr_demo_001"
}
```

`event_id`, `occurred_at`, `tenant_id`, and `correlation_id` help with duplication, tenancy, debugging and reconciliation. `order_ref` may be null if order creation failed; `error_code` may also be null for silent failures. The host should share only permitted identifiers, not unnecessary personal details. The agent can fetch missing context on demand via narrowly scoped, tenant-authorized connectors.

**Never ingest:** OTPs, card PAN/CVV, passwords, API secrets, full payment credentials, or unredacted personal data in logs. Encrypt transport, authenticate each tenant, restrict permissions, set retention limits, and keep an audit trail. Prefer allowlisted structured fields over raw log forwarding.

## 6. Critical design principles

- **Deterministic detection first:** Rules and reconciliation identify concrete failures; AI is used to interpret context, explain, classify exceptions and recommend next actions. Avoid making the LLM the only source of truth.
- **Company-controlled permissions:** Per-tenant allowed tools, thresholds, escalation rules and approval gates.
- **Idempotency:** Replayed webhooks and retried agent actions must not duplicate refunds, orders, or notifications.
- **Verify before acting:** Re-read current authoritative state immediately before sensitive operations.
- **Priority-based processing:** Fast incident intake; queue slow or non-urgent analysis. Do not block checkout on an external AI call.
- **Auditability:** Record observations, evidence, proposed action, approvals, API calls and final verified outcome.
- **Human fallback:** Unclear or unsafe incidents are routed to a human with context.
- **Prevention:** Show repeated patterns and recommended fixes; do not auto-edit production code in MVP.

## 7. Pragmatic hackathon MVP

### Must-have (build in this order)

1. **Mock commerce application**: simulate payment success, order success/failure, and a customer complaint input.
2. **FastAPI backend**: `POST /events`, `GET /incidents`, `GET /incidents/{id}`; use a test-only authentication key.
3. **Detection rule**: after grace period, reconcile payment against order status; create incident when mismatched.
4. **Agent-assisted case analysis**: access a small policy/FAQ knowledge base, inspect incident context, propose a resolution with reasoning and confidence caveats.
5. **Policy-gated mock action**: e.g., prepare a mock refund or escalate to human, no real money movement.
6. **Minimal dashboard**: incident feed, severity, evidence, suggested action, approval/escalation status and outcome.
7. **Demo + tests**: normal payment, silent failure, retry success, duplicate webhook, and unsafe action escalation.

### Nice-to-have (only after end-to-end flow works)

- Tiny JavaScript/Python SDK wrapper for event emission.
- Event delivery retry/queue, richer observability, latency dashboard.
- Preventive recommendations based on recurring incidents.
- Genuine payment provider sandbox integration.
- Additional customer-support domains.

### Suggested minimal stack

- Backend: **Python + FastAPI**
- Storage: **SQLite** for local prototype (upgrade later)
- Frontend: **React/Vite** or a simple FastAPI-served dashboard
- AI: an accessible LLM API with narrowly defined tools; deterministic fallback if API unavailable
- Event transport: JSON over HTTP; mock webhook sender
- Background check: basic polling/task runner adequate for prototype; use proper durable queue in production

**Potential later tools to evaluate, not dependencies for MVP:** OpenTelemetry (observability), Sentry (error tracking), Temporal (durable workflow execution), and Svix (webhook infrastructure). No vendor selection or integration was finalized.

## 8. Proposed demo script

1. Show a successful payment/order: no incident.
2. Trigger payment success but suppress order creation.
3. Event appears; after the configured check, dashboard opens `ORDER_NOT_CREATED_AFTER_PAYMENT`.
4. Agent shows linked transaction/order context and a short explanation.
5. Agent suggests a **mock** recovery action; the company policy requires approval.
6. Approve a simulated action; record the audit entry and verified status.
7. Replay the webhook: no second incident/action.
8. Show customer query UI: “My money was deducted, where is my order?” and retrieve the existing case, demonstrating explicit SA02 alignment.

## 9. Evaluation metrics (proposed, not measured)

- Silent-failure detection rate on scripted cases
- False positives after successful retries
- Detection latency (event to incident)
- Time to a resolution recommendation
- Duplicate-event/action prevention
- Percentage of agent recommendations grounded in retrieved policy
- Human escalation accuracy for uncertain/unsafe cases

Do not claim real production accuracy, cost reduction or customer satisfaction without tests.

## 10. Open decisions and risks

1. Is tomorrow's 2 PM hackathon requirement a **PPT only** submission, or a working prototype as well? This was asked but not answered; avoid assuming.
2. Which LLM provider/API is available, and what are its cost/latency limits?
3. Which actions can execute automatically versus requiring approval? Default to mock actions / approval.
4. What is a safe grace period and how will the demo accelerate waiting?
5. What exact customer-facing UI is needed to satisfy the chatbot requirement?
6. How will tenant authentication, event signatures, and rate limiting be represented in the MVP?

## 11. Instructions for Claude — proposed next step

We have **not built the MVP yet**. Use this document as context, not as proof that integrations exist.

**Claude, please:**

1. Audit this scope against SA02 and prioritize an achievable end-to-end demo.
2. Design a minimal file/folder structure and concrete API/data schemas.
3. Define an incident state machine and policy approval gates.
4. Implement or guide implementation in small working increments: mock payment/order events -> detection -> agent explanation -> dashboard -> duplicate-safe action.
5. Keep the LLM out of irreversible financial decisions; use mocked payments/refunds only.
6. Provide reproducible run instructions and a test plan, plus concise PPT-ready problem/solution/innovation text.
7. Explicitly mark mocked behavior, unverified assumptions, and future roadmap features.

**One-sentence pitch:** An API-first agentic support layer that identifies customer-impacting failures from business events and system signals, investigates with authorized context, and orchestrates policy-controlled resolution before customers need to complain.
