# SA02 — Razorpay Test Mode + LangGraph Automation
## Implementation Specification for the Existing MVP (Claude Handoff)

**Project:** Spectrum Hackathon — SA02 Intelligent Customer Support Automation  
**Prepared:** 10 December 2026  
**Purpose:** Add a credible payment-failure demonstration, deterministic detection, AI-assisted investigation, and controlled mock recovery to the **existing** SA02 MVP.  
**Companion context:** `SA02_Research_and_MVP_Handoff.md` (earlier research document).  
**Status:** Implementation plan, **not** a claim that any integration has been completed or tested.

> **Core pitch:** Our service detects customer-impacting failures by comparing verified payment events with expected business outcomes, then uses a policy-controlled AI workflow to investigate, recover safely, or escalate — sometimes before the customer contacts support.

---

## 0. Instructions to Claude: integrate, don't rebuild

1. **Inspect the current repository first.** Identify the existing frontend, backend, database, API routes, incident model, mock payment flow, agent workflow, environment variables, and tests.
2. **Preserve existing working screens, endpoints, and conventions.** Reuse existing incident tables, dashboard components, state management, and AI integration wherever possible.
3. **Compare current code with this spec** and implement only missing pieces. The paths, names, routes, and schemas below are proposed interfaces, **not assertions about the current repository**.
4. Implement in stages; run the existing tests (or add smoke tests) after each stage. Prefer a functioning demo to an ambitious but unreliable multi-agent architecture.
5. **Use Razorpay TEST credentials only.** Do not request, display, log, commit, or expose secrets. Keep real refunds, transfers, production credentials, and autonomous production writes out of scope.
6. Distinguish **verified data**, **simulated failure**, **AI suggestion**, **mock action**, and **confirmed outcome** in all UI copy.
7. Document configuration, database migrations, API contracts, run instructions, tests, and limitations in the repository README.

### What we have actually agreed in our discussion

- Product vision: a business-integrable API/SDK for proactive customer issue detection and automated support.
- Primary MVP vertical: e-commerce **payment success but merchant order creation/confirmation fails**.
- Event intake: API/webhook with selective, sanitized metadata, not every raw log.
- Silent failures: detect mismatches between expected and observed events, even if no exception log exists.
- Rules: each company controls access, allowed actions, thresholds, approvals, and escalation.
- AI role: investigate and recommend, using authorized data; deterministic code verifies and enforces rules.
- Automation: event → investigation → decision → approved **mock** recovery/escalation → verification → dashboard.
- Technology direction: FastAPI, database, LangGraph (workflow), LangChain/model API (LLM integration), Razorpay **Test Mode**.
- Commercial/product direction: optional SDK **later**; SDK is not required for this hackathon slice.

### Official SA02 alignment

Official statement: *“Develop an AI chatbot capable of understanding customer queries, retrieving information, resolving common issues and escalating complex cases.”*  
Our proactive engine extends this; **also keep a small customer query flow** (“I paid but where is my order?”), retrieving the linked incident and providing a grounded update/escalation. Without this, the demonstration may look like observability software rather than customer-support automation.

---

## 1. Scope and outcomes

### The product being demonstrated

A small merchant-facing operations dashboard and a customer-facing support interaction, powered by a backend that receives payment events, detects customer-affecting anomalies, investigates through a controlled graph, and records safe recovery actions.

### MVP acceptance story

> A demo user purchases a ₹500 item on the mock e-commerce website using **Razorpay Test Mode**. Razorpay reports a verified captured test payment. We deliberately suppress the merchant application's final order creation/confirmation. No programming exception is necessary. A reconciliation rule notices “payment captured, merchant order absent past the grace period,” creates an incident, and launches a LangGraph investigation. The agent checks authorized metadata and company policy, then suggests **mock fulfillment recovery** or a **mock refund request**. The dashboard shows the evidence, suggested resolution, approval, action history, and outcome. The customer support UI can look up and explain the same incident.

**Success = demonstrable end-to-end behavior, not real-money movement.**

### Must have

- Razorpay Test Mode Checkout flow or a complete mock fallback.
- A local checkout/purchase-intent record linked to the Razorpay order/payment.
- Secure webhook ingestion and/or verified server-side Razorpay status reconciliation.
- Scenario toggle that simulates failure of the merchant's internal order-confirmation step **after a test payment is verified**.
- Incident detector that identifies missing merchant order after a configurable grace interval.
- LangGraph investigation with policy-aware decision and an LLM-backed explanation.
- A safe mock recovery or escalation, with explicit approval for any refund-like action.
- Incident dashboard + basic customer support query route.
- Duplicate and delayed/out-of-order event handling, plus at least a small reproducible test suite.

### Explicitly NOT building in this iteration

- Production-grade multi-tenant SDK distribution, general-purpose agent builder, real bank transactions, live refunds, live customer messaging, automated code changes, an expensive multi-agent swarm, or comprehensive cross-provider payment orchestration.

---

## 2. Critical payment-system distinction (avoid an invalid demo)

**Razorpay Order and merchant Order are different entities.** Razorpay Standard Checkout requires a gateway-side **Razorpay order** to be created **before** payment. Therefore, “payment succeeded but no Razorpay order exists” is usually the wrong failure to simulate.

We will instead distinguish:

| Entity | Meaning | Example (illustrative) |
|---|---|---|
| `checkout_session` / `purchase_intent` | Our app records customer's intended purchase before starting payment | `checkout_7b2` |
| `razorpay_order_id` | Gateway order created server-side before Checkout | `order_...` |
| `razorpay_payment_id` | Gateway payment associated with the gateway order | `pay_...` |
| `merchant_order_id` | **Our shop's confirmed fulfillment/order record**, normally created only after verifying successful payment | `shopord_...` |
| `incident_id` | Our support/automation case | `inc_...` |

**The fault injection:** `razorpay_payment.status == "captured"` but `merchant_order_id IS NULL` (or merchant order is not confirmed) after the configured grace interval. The pre-payment purchase intent still exists so the system can reconcile reliably.

**Never use a frontend success toast as authoritative evidence of payment.** Use Razorpay server-side signature/status verification and/or a validated `payment.captured` webhook. `payment.authorized` is not equivalent to final capture.

---

## 3. Target integration architecture

```text
                    DEMO E-COMMERCE WEB APP
                      (keep existing UI)
          Customer checks out / asks a support question
                           |
                    FastAPI Backend
                           |
  [Create local purchase intent + Razorpay Test order]
                           |
                Razorpay Test Checkout
                           |
                Checkout callback (UI)
                  + Provider webhook
                           |
          Signature validation / API verification
                           |
       DB: checkout_session + payment / event ledger
                           |
    Merchant order-finalization component (FAULT TOGGLE)
             |                         |
           works                     suppressed
             |                         |
      merchant order created       merchant order missing
             |                         |
             +---- reconciliation after grace period ---+
                                           |
                                 Incident deduplication
                                           |
                                    LangGraph workflow
                           [fetch evidence / read policies]
                                           |
                               LLM explanation / proposal
                                           |
                             Deterministic policy enforcement
                                  /                   \
                       mock recovery         human escalation
                                  \                   /
                                   verify + audit log
                                           |
                           Operator dashboard / support chat
```

**Important separation:** A **Razorpay webhook** is an event sent by the payment provider. A **merchant application event** is a separate internal signal (for example `merchant.order.created`). A test-only event generator can simulate internal signals, but should not pretend to be Razorpay without valid signature verification.

---

## 4. Razorpay Test Mode integration, incrementally

### 4.1 Prerequisites

- Razorpay account with **Test Mode** enabled, a **test Key ID** and **test Key Secret**.
- Separate, independently chosen **webhook secret** (not assumed equal to the API secret).
- Backend reachable over HTTPS for webhook delivery: a permitted public staging URL is simplest. Localhost alone cannot receive provider webhooks. Some public tunnel/interceptor domains are blocked by Razorpay; the current Razorpay docs describe `zrok` as one possible tunnel, and a public staging domain may be more reliable.
- A frontend route with a demo product, e.g. `₹500` / **50000 paise**. **Amount must be constructed server-side**.
- `RAZORPAY_MODE=test` feature gate, with backend refusing use of live credentials for this demo.

### 4.2 Checkout flow

1. Browser invokes `POST /api/demo/checkout` with selected product/SKU, not an untrusted rupee amount.
2. Server calculates the price, creates `checkout_session(status="created")` locally, and creates a Razorpay **Order** through the server SDK/API with the correct amount/currency.
3. Store the returned `razorpay_order_id` on the local checkout record.
4. Return to frontend only the public **Test Key ID**, gateway order ID, amount, currency, and a local checkout reference (never the secret).
5. Open Razorpay Standard Checkout in the browser.
6. On Checkout success, the browser sends the received `razorpay_payment_id`, `razorpay_order_id`, and `razorpay_signature` to the backend `POST /api/payments/verify-checkout`.
7. Backend verifies the **checkout signature** and order association server-side and obtains current Razorpay payment status (or awaits verified capture webhook). The browser callback is not by itself proof of capture.
8. If captured, update local payment ledger and call the merchant order-finalization component. On the injected-failure scenario, intentionally skip finalization **without deleting the local checkout intent**.
9. Webhook processing and background reconciliation must still independently converge on the same truth even if frontend callback never arrives.

**Note:** Razorpay returns `razorpay_order_id` for gateway order, not our `merchant_order_id`; store both separately.

### 4.3 Webhook flow

Proposed route: `POST /api/webhooks/razorpay`.

Mandatory steps, in order:

1. Read **raw request bytes**, not parsed/re-serialized JSON.
2. Read `X-Razorpay-Signature` and validate HMAC using the configured **webhook secret** and raw body (or official Razorpay SDK helper).
3. Reject invalid signatures before recording business state. Do not silently bypass validation in Test Mode.
4. Read `x-razorpay-event-id`; deduplicate in an event ledger with a unique key. Respond successfully to harmless duplicates.
5. Parse **only after verification**; validate the event type and required fields.
6. For payment events, store a normalized event and reconcile current state from authoritative records as needed.
7. Acknowledge quickly (HTTP 2xx) **after durable receipt**; process downstream investigation asynchronously to avoid webhook timeouts.
8. Do not assume webhooks always arrive in order. A late `payment.authorized` must not revert a previously confirmed `captured` payment.
9. Do not trust event payload alone when about to take a sensitive action; recheck current payment and merchant order state.

Recommended subscriptions (check availability in the chosen account): `payment.authorized`, `payment.captured`, `payment.failed`, potentially `order.paid`. Base the main silent-failure check on **verified captured state**, not the arrival of a single event.

**Two distinct signature checks:**
- **Checkout signature**: validates the browser checkout response using the Razorpay order/payment IDs and API secret.
- **Webhook signature**: validates provider-originated event bytes using the *webhook* secret.

These checks are **not interchangeable**.

### 4.4 If webhook delivery is unavailable during the demo

- Use verified backend `GET payment/order status` through Razorpay Test API after checkout callback, **plus a short reconciliation poll** for captured payments.
- Keep the webhook route implemented and test it with a locally generated **correctly signed test fixture** (only on a test-only route or in unit tests).
- Label the event source on dashboard as `razorpay_webhook_verified`, `razorpay_api_verified`, or `internal_simulation`.
- Never show mock webhook payloads as genuine Razorpay notifications.

---

## 5. Fault injection: how to create a reproducible silent failure

**Do not attempt to force Razorpay itself to malfunction.** Introduce a controlled fault in **our merchant application's order-finalization logic**, where real businesses commonly have coordination failures.

### Demo-only scenarios (from a guarded admin/test control)

| Key | Trigger | Observable result | Expected system behavior |
|---|---|---|---|
| `NORMAL` | Verified test payment | Merchant order created | No incident |
| `ORDER_WRITE_SKIPPED` | Verified captured payment | Merchant order absent | Incident after grace interval |
| `ORDER_WRITE_DELAYED` | Verified payment | Order created shortly after | Avoid false positive/close pending check |
| `DUPLICATE_WEBHOOK` | Same provider event replayed | Duplicate event delivery | One ledger event, one incident/action |
| `PAYMENT_FAILED` | Failed test transaction | Payment not captured | No missing-order-after-capture incident; show appropriate failure response |
| `GATEWAY_STATUS_UNKNOWN` | Simulated API timeout | Cannot confirm authoritative payment state | Mark verification pending; no recovery action |
| `ORDER_CREATED_DURING_APPROVAL` | Order created while incident open | Old recommendation becomes stale | Recheck and cancel/close proposed recovery |

How to implement:

1. `DEMO_FAULT_MODE` is **server-side** and permitted only in test/demo environment.
2. `finalize_merchant_order(checkout_id, verified_payment)` uses the fault mode: normal creates the order; `ORDER_WRITE_SKIPPED` records an intentional test fault and exits without creating the merchant order.
3. Treat silent failure as absence of an expected state transition; no fake stack trace is required.
4. Record fault mode in audit metadata, but **do not let the detection algorithm depend on this label**. It must discover the missing order via comparison.
5. Demo can use `DEMO_GRACE_SECONDS=10` or `15` for visibility. Real-world grace intervals are business-specific and often longer; **do not claim the demo threshold is a universal SLA**.
6. Protect the fault-setting route from public access, disable it outside demo/test, and show a visible `SIMULATION` banner.

**Fallback before Razorpay works:** Use a test-only “Simulate Verified Capture” fixture endpoint that exercises the same downstream ledger/detector/graph path; clearly label it as a simulation. Swap the adapter to real Razorpay Test status when ready.

---

## 6. Minimal event contract and data storage

### 6.1 Normalized internal event (illustrative)

```json
{
  "event_id": "evt_local_0001",
  "source": "razorpay_webhook_verified",
  "event_type": "payment.captured",
  "tenant_id": "demo_shop",
  "checkout_id": "checkout_7b2",
  "razorpay_order_id": "order_test_example",
  "razorpay_payment_id": "pay_test_example",
  "merchant_order_id": null,
  "amount_paise": 50000,
  "currency": "INR",
  "payment_status": "captured",
  "customer_ref": "cust_demo_01",
  "occurred_at": "2026-12-10T09:00:00Z",
  "received_at": "2026-12-10T09:00:02Z",
  "correlation_id": "corr_demo_01",
  "error_code": null
}
```

**Warning:** This is an **internal normalized shape**, not a copy of Razorpay's webhook JSON. Razorpay webhook data includes provider-specific nested entities; map fields with a provider adapter after signature validation. IDs above are illustrative strings, not actual provider responses.

### 6.2 Tables (reuse current schema if equivalent)

**`checkout_sessions`**
- `id`, `tenant_id`, `customer_ref`, `product_ref`, `expected_amount_paise`, `currency`
- `razorpay_order_id` unique nullable until generated, `merchant_order_id` nullable
- `status`, `created_at`, `last_checked_at`

**`payments`**
- `razorpay_payment_id` unique, `razorpay_order_id`, `checkout_id`, `status`
- `amount_paise`, `currency`, `verified_at`, `verification_source`

**`event_ledger`**
- `id`, `provider`, `external_event_id` unique per provider/account, `event_type`
- `received_at`, `processed_at`, `signature_validated`, `normalized_payload` (safe subset)

**`merchant_orders`**
- `id`, `checkout_id` unique (one confirmed merchant order per checkout), `status`, `created_at`

**`incidents`**
- `id`, `tenant_id`, `checkout_id`, `razorpay_payment_id`, `type`, `severity`
- `status`, `first_detected_at`, `updated_at`, `evidence`, `agent_summary`, `proposed_action`
- unique dedupe constraint (for example `tenant_id + type + checkout_id` for one active incident)

**`action_ledger`**
- `id`, `incident_id`, `action_type`, `action_key` unique, `approved_by`, `execution_status`, `result`, `created_at`

**`audit_log`**
- actor, actor_type (`system`, `agent`, `human`), action, result, timestamp, sanitized evidence reference

Use SQLite for a one-process demo if already chosen; avoid concurrent worker setups beyond its operational limits. A durable queue/production database comes later.

### 6.3 Data minimization

- Allowed: opaque customer reference, checkout reference, Razorpay order/payment IDs, authorized payment status, error category, time, amount/currency, correlation ID.
- Not allowed in telemetry or LLM prompts: OTP, card PAN, CVV, passwords, Razorpay secrets, raw authorization headers, full card details, unnecessary PII.
- Send **minimal case-specific evidence** to the model; enforce tenant-scope before retrieval.
- Redact raw webhook payloads before general logging. Store only data necessary for debugging and the demo.

---

## 7. Deterministic detector and reconciliation

### 7.1 Rule: `CAPTURED_WITHOUT_MERCHANT_ORDER`

**Eligibility:** a `checkout_session` has a Razorpay payment verified as `captured` with expected amount and currency matching, and is past the configured grace period.

**Investigation trigger:** no corresponding **merchant** order confirmed.

**Decision algorithm (pseudocode, not a final code drop):**

```text
for each checkout pending fulfillment after grace time:
    payment = trusted_payment_status(checkout.razorpay_order_id)
    if payment cannot be verified:
        mark VERIFICATION_PENDING; retry safely; continue
    if payment is not captured:
        do NOT open CAPTURED_WITHOUT_MERCHANT_ORDER; continue
    if payment amount/currency/order association mismatch:
        escalate payment verification anomaly; continue
    merchant_order = lookup_merchant_order(checkout.id)
    if merchant_order is confirmed:
        close stale mismatch incident if any; continue
    upsert one incident CAPTURED_WITHOUT_MERCHANT_ORDER
    enqueue agent investigation once per incident version
```

**Important:** This is a merchant-order reconciliation rule, not a claim that funds have actually settled into a bank account.

### 7.2 Where this runs

- On verified payment capture event, **schedule a delayed check**; do not sleep inside the request handler.
- Also run an inexpensive periodic reconciliation scan so a missed webhook cannot permanently hide an issue.
- For demo, a simple SQLite-backed scheduled check or periodic polling endpoint can be adequate; persistence matters more than framework complexity. For production use a durable queue/worker.

### 7.3 Severity and timing

- Confirmed captured payment + missing order past grace: **high**, investigate quickly.
- Payment status unknown because provider unreachable: **verification pending**, potentially high operational priority but **no financial action**.
- Repeated webhook deliveries: normal transport behavior, not necessarily a customer incident.
- Use configurable thresholds per merchant; `10–15s` is a demo speed-up only.

---

## 8. LangGraph / model API automation

### 8.1 Why LangGraph?

LangGraph allows a small **stateful flow** mixing deterministic checks with an LLM-backed reasoning node. LangChain or a provider SDK may connect to the chosen model API. **Do not let the LLM decide whether a payment is captured or bypass hardcoded permissions.**

### 8.2 Minimal graph

```text
START
  |
fetch_verified_evidence  [deterministic: DB + test Razorpay read]
  |
read_company_policy      [deterministic: local policy/FAQ]
  |
investigate_with_llm    [analysis + short structured proposal]
  |
validate_proposal        [deterministic: state, policy, allowed actions]
  |
  +------ no confirmed issue ----------> close_case ----> END
  |
  +------ permitted safe mock fix ------> perform_mock_fix
  |                                            |
  |                                        verify_mock_outcome ---> END
  |
  +------ approval needed --------------> human_approval
  |                                            |
  |                         approved -> recheck state -> perform_mock_fix
  |                         rejected -> escalate + audit ---> END
  |
  +------ insufficient info ------------> escalate + audit ---> END
```

Potential implementation:
- StateGraph with `incident_id`, `tenant_id`, `checkout_id`, `payment_verified`, `merchant_order_exists`, `policy`, `evidence`, `proposed_action`, `reason`, `status`, `approval`.
- `thread_id = incident_id` and a checkpointer to support pauses. Use LangGraph `interrupt()`/`Command(resume=...)` only if time and the existing app architecture support persistent graph state; otherwise implement **database-backed `awaiting_approval` status** as a simpler MVP equivalent.
- One LLM node; no need for separate Billing/Payments/Support subagents.
- Structured model output with Pydantic or an equivalent JSON schema; validate model output before policy routing.
- LLM API unavailable: use a deterministic default explanation and escalate, never execute a financial action based on missing model output.

### 8.3 Allowed tools (read-only by default)

| Tool | Responsibility | Allowed effect |
|---|---|---|
| `get_checkout(checkout_id)` | Read local purchase intent | Read |
| `get_verified_payment(checkout_id)` | Read server-verified payment record; optionally provider Test API | Read |
| `get_merchant_order(checkout_id)` | Inspect merchant fulfillment | Read |
| `get_company_policy(tenant_id)` | Read permitted actions, thresholds and support rules | Read |
| `create_mock_recovery(incident_id, action_key)` | Record demo recovery in local app | Test-only write, policy-gated |
| `escalate_incident(incident_id)` | Open/mark human support case | Audited write |

**Do not expose a generic unrestricted HTTP request, SQL execution, filesystem write, or real Razorpay refund tool to the LLM.** The graph can propose `MOCK_RECREATE_ORDER`, `MOCK_REFUND_REQUEST`, `ESCALATE`, `WAIT_AND_RECHECK`, `NO_ACTION`; deterministic code executes only allowed transitions.

### 8.4 Recommended structured AI response

```json
{
  "diagnosis": "Verified captured test payment has no matching confirmed merchant order.",
  "evidence_refs": ["checkout_7b2", "pay_test_example"],
  "proposed_action": "MOCK_RECREATE_ORDER",
  "reason": "Fulfillment did not complete after payment confirmation.",
  "needs_human_approval": true,
  "customer_message": "Your payment was confirmed, but we are checking your order confirmation.",
  "developer_prevention_tip": "Make order finalization idempotent and reconcile captured payments periodically."
}
```

The agent **proposes** a disposition; the server independently checks it against current provider/merchant status and company policy.

### 8.5 Tenant policy file example (demo defaults)

```yaml
tenant_id: demo_shop
payment_grace_seconds: 15       # Demo-only acceleration
allowed_actions:
  - WAIT_AND_RECHECK
  - MOCK_RECREATE_ORDER
  - MOCK_REFUND_REQUEST
  - ESCALATE
require_human_approval:
  - MOCK_REFUND_REQUEST
  - MOCK_RECREATE_ORDER
real_refunds_enabled: false
real_payment_mode_enabled: false
unknown_payment_status_action: ESCALATE
```

No AI-suggested changes to this policy can take effect without a trusted administrator editing the config.

---

## 9. Proposed API surface (adapt to existing routes)

| Method | Route | Purpose | Auth |
|---|---|---|---|
| `POST` | `/api/demo/checkout` | Create local intent + Razorpay test order | Demo user/session |
| `POST` | `/api/payments/verify-checkout` | Verify checkout signature and reconcile payment | Session + server check |
| `POST` | `/api/webhooks/razorpay` | Raw-body signature validation + event ingestion | Razorpay HMAC |
| `POST` | `/api/internal/events` | Authenticated merchant app events | Internal service key |
| `GET` | `/api/incidents` | List incidents | Operator |
| `GET` | `/api/incidents/{id}` | Evidence, history, proposed actions | Operator |
| `POST` | `/api/incidents/{id}/approve` | Approve one mock action, after revalidation | Operator/admin |
| `POST` | `/api/incidents/{id}/reject` | Reject action; escalate | Operator/admin |
| `POST` | `/api/support/query` | Customer question → linked safe incident summary | Customer-scoped session |
| `POST` | `/api/demo/fault-mode` | Enable fault injection in test-only environment | Protected demo admin |
| `POST` | `/api/demo/reconcile` | Optional trigger for demo-only reconciliation | Protected demo admin |

**Do not add redundant routes if the current MVP already offers equivalents.** All endpoint names are suggestions.

### Sample `/api/demo/checkout` result

```json
{
  "checkout_id": "checkout_7b2",
  "razorpay_order_id": "order_test_example",
  "key_id": "rzp_test_PUBLIC_EXAMPLE",
  "amount_paise": 50000,
  "currency": "INR",
  "mode": "test"
}
```

The return example is schematic. Only the public test Key ID is sent to browser. The secret stays on the backend.

### Incident lifecycle

```text
candidate → verifying → open → investigating
                           ├→ no_issue / closed
                           ├→ awaiting_approval → executing_mock_action → verifying_outcome → resolved
                           └→ escalated → human_handling → resolved/closed
```

Implement explicit transition guards. A dashboard button must not be able to approve a stale or already-executed action.

---

## 10. UI changes to the existing MVP

### Demo commerce page

- Product card: `Demo Headphones — ₹500` (or reuse the existing product).
- Button: **Pay with Razorpay (Test Mode)**.
- Scenario selector (visible only to demo admin): `Normal` / `Skip merchant order creation` / `Delayed order creation`.
- Label every test checkout clearly: **TEST MODE — no real funds transferred**.
- After checkout, display one of: `Payment verification pending`, `Test payment confirmed, order pending`, `Order confirmed`, or `Payment failed`; do **not** say “order placed” until merchant fulfillment is created.

### Incident dashboard

Display:
- Status (new / investigating / approval needed / resolved / escalated).
- Problem type: `Captured payment; merchant order missing`.
- Test payment ID and checkout ID; merchant order state.
- Event timeline: verified event → deadline → detected mismatch → agent investigation → proposed action → approval → outcome verification.
- Which evidence came from provider API/webhook, internal store, or simulation.
- AI explanation **as suggestion**, not validated fact unless backed by evidence.
- `Approve Mock Recovery`, `Reject`, `Escalate` with authorization checks.
- Duplicate webhook suppression indicator (nice-to-have).

### Customer support/chat interaction (necessary for SA02)

Example question: *“My payment went through, but where is my order?”*

Back-end verifies the customer has permission to see the referenced checkout, retrieves sanitized incident status, and answers with a truthful update. If the issue is unknown or unresolved, offer escalation and preserve context. **Do not expose other customers' payments or internal stack traces.**

---

## 11. Idempotency and race-condition protections

### Critical invariants

1. A single provider event ID is processed at most once in the event ledger (per account/provider).
2. A checkout must never generate multiple **merchant orders** due to retry.
3. A single `CAPTURED_WITHOUT_MERCHANT_ORDER` issue should not create endless duplicate active incidents.
4. Each mock recovery uses a stable unique `action_key` and cannot execute twice.
5. Before approving or executing, re-read **current verified payment** and **current merchant order**.
6. If merchant order appears during investigation/approval, close or downgrade the incident; do not perform obsolete recovery.
7. If Razorpay verification is unavailable or ambiguous, **pause/escalate**; never assume a charge succeeded.
8. Missing webhook is not proof of payment failure; reconciliation polling can recover missed events.
9. A duplicate checkout/payment attempt is not equivalent to a duplicate webhook; distinguish by payment IDs.
10. Test-only fault injection cannot be accessed in live mode.

### Example race

```text
T+0s:  payment captured (verified)
T+15s: no merchant order → incident opened
T+18s: AI proposes a mock refund
T+20s: delayed merchant order creation succeeds
T+22s: operator clicks Approve Mock Refund
=> system rechecks state, detects valid order, blocks outdated refund recommendation
```

---

## 12. Automated test matrix and demo criteria

| Test ID | Setup | Expected result |
|---|---|---|
| T01 | Normal test payment, order created | No missing-order incident |
| T02 | Captured payment; merchant order skipped | One incident after grace interval |
| T03 | `payment.authorized` but not captured | **No** captured-payment incident |
| T04 | Gateway payment status unknown / API timeout | `verification_pending`; no mock action |
| T05 | Failed test payment | Proper failure status; no missing-order-after-capture incident |
| T06 | Same signed webhook delivered twice | One event processed, no duplicate action |
| T07 | Captured arrives before authorized | Captured state preserved, no regression |
| T08 | Merchant order appears before grace expires | No incident |
| T09 | Merchant order appears after incident created | Stale recovery blocked, case reconciled |
| T10 | Incorrect webhook signature | Rejected without event or incident writes |
| T11 | Agent/model API unavailable | Safe deterministic explanation or human escalation |
| T12 | Operator approves same action twice | Exactly one mock action ledger entry |
| T13 | Customer queries someone else's checkout | Access denied, no data leakage |
| T14 | Fault injection attempted outside test mode | Forbidden |
| T15 | Missing real webhook; API status confirms capture | Reconciliation still detects missing merchant order |

### Minimum demo walk-through

1. Display normal successful **Razorpay TEST** checkout and confirmed merchant order.
2. Select `Skip merchant order creation` and complete a second **test** checkout.
3. Show that Razorpay captured the **test** payment, but **our shop order** is missing.
4. Detector creates one incident after demo grace interval (without relying on an exception log).
5. LangGraph retrieves evidence and the company policy; LLM explains and suggests next step.
6. Dashboard shows **Awaiting approval** for mock recovery.
7. Approve `MOCK_RECREATE_ORDER` (or simulate a refund request), verify exactly one local action and a resolved case.
8. Replay the same event and demonstrate no duplicate action.
9. Ask support UI “Where is my order?” and show the reconciled case and its resolution.

### Definition of done

- Demo works with real Razorpay **Test Mode** records **or** the clearly labelled full mock fallback.
- Source of every observation is visible.
- No real charge, refund, or payout occurs.
- No actual credentials included in code/git/screenshots.
- At least T01, T02, T04, T06, T09, T10, T11, T12 pass.
- Core customer query + retrieval + escalation path exists.
- README shows how to run and which parts are simulated.

---

## 13. Suggested small directory additions (only if missing)

```text
backend/
  app/
    api/
      payments.py             # checkout + server verification
      razorpay_webhooks.py     # raw signature, dedup, enqueue
      incidents.py            # case state and operator actions
      support.py              # SA02 customer query
      demo.py                 # protected demo toggles
    services/
      razorpay_adapter.py     # test-only provider client, mapper
      merchant_orders.py      # merchant order finalization/fault mode
      reconciliation.py       # rule-based outcome detector
      policy_engine.py        # safe action/approval enforcement
    workflows/
      incident_graph.py       # LangGraph investigate/propose/route
    models/
      ...                     # reuse current DB models first
  tests/
    test_checkout.py
    test_webhooks.py
    test_reconciliation.py
    test_policy_and_actions.py
frontend/
  ...                         # modify existing demo, dashboard, support views
.env.example
README.md
```

If existing folders or names differ, follow the repository's architecture; the example is not a mandate to restructure.

### Suggested environment variables

```dotenv
APP_ENV=development
RAZORPAY_MODE=test
RAZORPAY_KEY_ID=rzp_test_REPLACE_ME
RAZORPAY_KEY_SECRET=REPLACE_ME_SERVER_ONLY
RAZORPAY_WEBHOOK_SECRET=REPLACE_ME_SERVER_ONLY
WEBHOOK_PUBLIC_URL=https://your-staging-host.example/api/webhooks/razorpay
DEMO_FAULT_INJECTION_ENABLED=true
DEMO_GRACE_SECONDS=15
LLM_PROVIDER=your_existing_provider
LLM_MODEL=your_existing_model
LLM_API_KEY=REPLACE_ME_SERVER_ONLY
DATABASE_URL=sqlite:///./sa02_demo.db
```

Do not copy actual keys into `.env.example`; add `.env` to `.gitignore`. Gate real payment mode and real refunds off independently of environment variables.

---

## 14. Recommended build sequence and checkpoints

### Phase A — Make the silent-failure scenario work with existing mock data

- Preserve the existing app; implement/confirm `checkout_session`, merchant order status, and the `ORDER_WRITE_SKIPPED` toggle.
- Detect a captured payment + missing merchant order; open a single incident.
- Verify the dashboard sees it. **Do not begin Razorpay UI or model integration until this works.**

### Phase B — Connect Razorpay Test Mode to the exact same downstream flow

- Add server-side Razorpay order creation, browser test Checkout, checkout signature verification, and validated webhook endpoint.
- Normalize provider events into existing payment ledger.
- Reconcile authoritative captured status, then hand off to same merchant finalizer and detector from Phase A.
- If public webhook delivery is blocked, demonstrate test-mode API verification and documented webhook signature tests rather than disabling security.

### Phase C — LangGraph automation

- Reuse existing model API if already configured.
- Add evidence retrieval, policy lookup, one structured LLM analysis, server-side policy routing.
- Add mock recovery with optional human approval and verification, persistence, and audit.

### Phase D — UI + SA02 completeness

- Update dashboard with status timeline, source labels, action buttons, simulated/test badges.
- Add the customer-facing question → incident retrieval → truthful answer/escalation route.
- Run core tests; record a demo and capture evidence screenshots for submission.

**Cut scope rather than cut safety:** If time is constrained, omit a complex agent graph, downloadable SDK, webhook tunnel, and polished animations before removing signature verification or idempotency protections.

---

## 15. Honest limitations to state to judges

- “Razorpay Test Mode exercises realistic checkout and payment state without transferring actual funds.”
- “The order-finalization defect is intentionally injected into the merchant demo application; this is not a Razorpay vulnerability.”
- “The AI investigates and proposes actions; deterministic rules verify payment and enforce permissions.”
- “Recovery is simulated locally. Live financial actions are out of scope.”
- “Our solution demonstrates a **generalizable architecture**, not a validated production-ready SDK or proven reduction in support costs.”
- “The current build focuses on one vertical, while the broader product could later support deliveries, subscriptions, account errors, etc.”

### Evaluation metrics to display, if measured

- Detection latency on demo data.
- Correct identification of missing-order scenarios across fixtures.
- False positives when merchant order appears within grace.
- Number of duplicate events suppressed.
- Unauthorized or stale actions blocked.
- Time from detection to suggested next step.

Use real test results; do not invent accuracy, saved cost, or SLA claims.

---

## 16. Validated implementation references (checked 10 Dec 2026)

- Razorpay — Python server integration and Standard Checkout flow:  
  https://razorpay.com/docs/payments/server-integration/python/integration-steps/
- Razorpay — Validate and test webhooks, raw-body signature, deduplication, out-of-order events, tunnel restrictions:  
  https://razorpay.com/docs/webhooks/validate-test/
- Razorpay — Webhooks overview:  
  https://razorpay.com/docs/webhooks/
- Razorpay — Test Mode and payment gateway testing background:  
  https://razorpay.com/blog/payment-gateway-testing
- LangGraph — Python overview, `StateGraph`, deterministic/agentic steps:  
  https://docs.langchain.com/oss/python/langgraph/overview
- LangGraph — Interrupts, persistence, thread IDs, approval flow:  
  https://docs.langchain.com/oss/python/langgraph/interrupts

**Implementation note:** Consult the currently installed SDK/library versions and exact API samples when coding. Never assume older example snippets, event object shapes, or test-payment instruments are universally valid for every Razorpay account configuration.

---

## 17. Ready-to-paste instruction to Claude

> You are extending an EXISTING SA02 Intelligent Customer Support Automation MVP, not creating a new application. Read `SA02_Research_and_MVP_Handoff.md` and this integration spec. Inspect the repository and summarize what already exists versus missing functionality. Preserve the current UI, API, database, and working behavior. First implement the deterministic mock silent-failure scenario using separate Razorpay-order and merchant-order concepts, then connect Razorpay TEST Mode through verified checkout + signed webhooks/API reconciliation, then add a minimal LangGraph investigation with structured LLM output, company policy checks, mock resolution and audit, and finally surface the incident in dashboard and customer support chat. Build in testable vertical slices, avoid real refunds, keep secrets server-side, make event/action handling idempotent, recheck current state before action, and document tests and run instructions. Ask for test-mode secrets through environment configuration rather than chat. If code differs from this plan, adapt to the current repository and explain the difference. Prioritize a demonstrable, safe, end-to-end flow over unnecessary new frameworks.
