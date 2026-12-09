# Qubix SA02 MVP: Implementation Plan & Execution

Dec 9, 2026 · @Shivang

## Overview

The Qubix MVP for SA02 is a working prototype: a FastAPI backend that detects silent payment/order failures, explains them, and resolves them through policy-gated, human-approved mock refunds, plus a customer support query path. It was built in 8 commits on 9 Dec 2026 and lives at [shivang5209/Qubix](https://github.com/shivang5209/Qubix).

**Official brief (SA02):** develop an AI chatbot capable of understanding customer queries, retrieving information, resolving common issues and escalating complex cases.

**Our extension:** proactive detection. The system spots customer-impacting failures from business events (for example, payment succeeded but no order was created) before the customer complains. This is our proposed extension, not organizer wording, so the customer-facing query path is kept to stay directly aligned with SA02.

**What is mocked:** the shop's payment and order services, the payment provider, refunds (no money moves), customer notifications (generated, not sent) and authentication (one static test key per tenant).

**Sources:** `SA02_Research_and_MVP_Handoff.md` (the plan) and the repo's commit history, `docs/` and code (the execution).

## MVP plan

The handoff set seven must-have items, to be built in order, and allowed nice-to-haves only once the end-to-end flow worked.

**Must-have, in build order**

1. Mock commerce app: simulate payment success, order success or failure, and a customer complaint.
2. FastAPI backend: `POST /events`, `GET /incidents`, `GET /incidents/{id}`, with a test-only API key.
3. Detection rule: after a grace period, reconcile payment against order status and open an incident on mismatch.
4. Agent-assisted analysis: read a small policy/FAQ knowledge base and propose a resolution with reasoning and confidence.
5. Policy-gated mock action: prepare a mock refund or escalate to a human. No real money moves.
6. Minimal dashboard: incident feed, severity, evidence, suggested action, approval status and outcome.
7. Demo and tests: normal payment, silent failure, retry success, duplicate webhook, unsafe-action escalation.

**Nice-to-have:** a small JS/Python SDK, event retry queue, latency dashboard, preventive recommendations, a real provider sandbox, more support domains.

**Planned stack:** Python + FastAPI, SQLite, a FastAPI-served dashboard (or React/Vite), an LLM with narrow tools plus a deterministic fallback, JSON over HTTP for events, and a simple polling task for background checks.

**Non-negotiables from the plan:** rules detect and the LLM explains; verify state before acting; every action idempotent; the LLM never makes an irreversible financial decision.

## Execution

All seven must-have items shipped in eight commits on 9 Dec 2026, in close to the planned order. Newest first:

| Commit | What it delivered | Plan item |
| --- | --- | --- |
| `3c22197` | README: scope note, problem background, data rules, metrics, open decisions | Docs |
| `48f4661` | Full README with quick start and SA02 coverage; terminal backup demo (`scripts/demo_cli.py`) | 7 |
| `c580bc2` | Docs 01–07: architecture, API contract, state machine and policy, test plan, demo script, pitch text, roadmap | Handoff ask 2, 3, 6, 7 |
| `edef0b2` | End-to-end tests for all demo scenarios, 13 passing at the time (`tests/test_flows.py`) | 7 |
| `7f8f9c0` | FastAPI routes, mock commerce scenarios, incident console dashboard | 1, 2, 6 |
| `6ddf9e9` | Verify-before-act, idempotent mock refund, customer support query path | 5, SA02 chat |
| `309de83` | Reconciliation rules, incident state machine, agent analysis, policy gate, mock gateway, knowledge base | 3, 4, 5 |
| `829bf18` | SQLite storage, event contract, idempotent ingestion | 2 |
| `2177e0f` | Research handoff, project scaffold, requirements | Setup |

The build went bottom-up: storage and ingestion, then detection and analysis, then actions, then the API and dashboard on top, then tests and docs. The mock commerce app (item 1) arrived with the API layer, not first as the plan listed, because scenarios drive the real `POST /events` path.

## Architecture and code map

&#91;embedded content: Qubix MVP pipeline · 8 stages, 3 side components\]

Events flow top to bottom through one module per stage. The customer chat reads the same incident store, so a customer who writes in after a proactive detection is linked to their existing case. Everything runs in one FastAPI process with SQLite and an in-process reconciler loop.

## API, state machine and policy

The API takes events in, exposes incidents with their full audit trail, and lets a human approve or escalate. Every endpoint except `/`, `/health` and `GET /demo/scenarios` needs the `X-API-Key` header.

| Endpoint | Purpose |
| --- | --- |
| `POST /events` | Ingest `payment.succeeded`, `payment.failed`, `order.created`; 202 accepted or `duplicate_ignored`, 401/403 on auth, 422 on any non-allowlisted field |
| `GET /incidents?state=…` | List incidents, optionally by state |
| `GET /incidents/{id}` | Incident, evidence, agent analysis, policy decision, outcome, audit log |
| `POST /incidents/{id}/approve` | Run the verified, idempotent mock action; 409 if not awaiting approval, 503 if provider down |
| `POST /incidents/{id}/escalate` | Hand to a human with a note |
| `POST /support/query` | SA02 chatbot: intent, case lookup, KB answer, or new escalated case |
| `/demo/*`, `POST /detection/run` | Mock-only demo controls: scenarios, fast-forward, provider up/down, reset |

Incident types: `ORDER_NOT_CREATED_AFTER_PAYMENT`, `DUPLICATE_PAYMENT`, `CUSTOMER_REPORTED`.

&#91;embedded content: Incident state machine · 7 states\]

A rule opens each incident in `detected`. Transitions are enforced in `state_machine.py`; an invalid move raises an error, and every move is audited with its actor.

**Policy gate** (`policy.py`, per tenant in `config.py`), first match wins:

1. Agent recommends escalate → escalate.
2. Action not in `allowed_actions` → escalate.
3. Amount above `escalate_above_amount` (demo: INR 5000) → escalate.
4. Confidence below `min_confidence` (demo: 0.7) → escalate.
5. Action in `approval_required_for` (demo: `mock_refund`) → require approval.
6. Otherwise → auto-execute (mock only).

**On approve:** state must be `awaiting_approval`; the order and provider are re-read; the idempotency key `{incident}:{action}` is inserted (if it exists, nothing runs); the mock refund runs with that key; only a `settled` read-back moves the incident to `resolved`.

## Safety and privacy

Every safety principle in the plan has a concrete enforcement point in code.

| Principle | How it is enforced |
| --- | --- |
| Deterministic detection first | SQL reconciliation rules open incidents; the LLM never decides that something failed |
| LLM out of money decisions | Agent output limited to an allowlist; policy engine and a human approver decide; refunds are mocked |
| Verify before acting | `actions.execute_action` re-reads order and provider state immediately before the refund |
| Idempotency | `events.event_id` primary key; `UNIQUE(tenant, type, transaction_ref)` on incidents; `actions.idempotency_key` primary key |
| No assumptions on uncertainty | Provider unreachable → `verification_pending`, re-checked automatically on recovery |
| Minimal data | Allowlisted event fields only (`extra="forbid"`); card numbers, OTPs and similar are rejected with HTTP 422 |
| Auditability | Every detection, analysis, policy decision, approval, action and state change goes to `audit_log` with its actor |
| Company control | Grace period, allowed actions, approval gates and limits are per-tenant config (`config.py`) |

**Never ingested:** OTPs, card PAN/CVV, passwords, API secrets, full payment credentials, unredacted personal data. **Not done:** automatic code changes; the agent may only recommend preventive fixes.

## Testing and demo

The test plan records 13 of 13 end-to-end scenarios passing on 9 Dec 2026. Tests use a temporary SQLite database, no background loop and the deterministic rules engine. They have not been re-run since the repo was pushed.

| # | Scenario | Expected | Test |
| --- | --- | --- | --- |
| 1 | No or wrong API key | 401 | `test_auth_required` |
| 2 | Event contains `card_number` | 422, rejected | `test_extra_sensitive_fields_rejected` |
| 3 | Payment + order | No incident | `test_happy_path_no_incident` |
| 4 | Payment, no order, inside grace period | No incident yet | `test_grace_period_respected` |
| 5 | Payment, no order, after grace | Incident → approval → resolved; second approve 409 | `test_silent_failure_approve_refund_resolves` |
| 6 | Payment fails, retry succeeds | No false incident | `test_retry_success_no_false_incident` |
| 7 | Same webhook twice | One incident | `test_duplicate_webhook_ignored` |
| 8 | Two payments for one order | `DUPLICATE_PAYMENT` | `test_duplicate_payment_detected` |
| 9 | Silent failure above INR 5000 | Escalated, no action | `test_high_value_escalates` |
| 10 | Provider down during detection | `verification_pending`, then recovers | `test_gateway_down_parks_then_recovers` |
| 11 | Order arrives before approval | Dismissed, no refund | `test_order_appears_before_approval_dismisses` |
| 12 | Customer asks after detection | Reply links existing case | `test_customer_query_finds_proactive_case` |
| 13 | Customer reports unseen issue | New case, escalated | `test_customer_query_without_signal_opens_case` |

**How to run**

```bash
pip install -r requirements.txt
uvicorn backend.app.main:app --reload   # console at http://localhost:8000, API docs at /docs
python -m pytest -q                     # tests
python scripts/demo_cli.py              # terminal demo, server running
```

Demo key: `X-API-Key: demo-key-123` (test-only). Setting `ANTHROPIC_API_KEY` switches explanations to an LLM; otherwise the rules engine is used.

**Demo script (about 4 minutes)**

1. Happy path: payment and order arrive, no incident.
2. Silent failure: payment succeeds, order never created, no error log.
3. Fast-forward past the grace period: `ORDER_NOT_CREATED_AFTER_PAYMENT` opens after the provider is re-checked.
4. Open the incident: the agent explains, recommends a refund and cites the refund policy; policy requires approval.
5. Approve: order and provider re-checked, idempotency key taken, mock refund run and read back, all audited.
6. Replay the webhook: ignored, no second incident or refund.
7. Customer chat, "My money was deducted, where is my order?": linked straight to the existing case.
8. Optional: a high-value failure escalates to a human; provider down parks the case in `verification_pending` until it recovers.

Backup if the UI misbehaves: `python scripts/demo_cli.py` or the `/docs` page.

## Plan vs delivered

All seven must-haves were delivered; none of the nice-to-haves were.

| Plan item | Status | Notes |
| --- | --- | --- |
| 1. Mock commerce app | Delivered | `mock_scenarios.py`; 5 scenarios + webhook replay through the real ingestion path |
| 2. FastAPI backend | Delivered | Plus approve/escalate, support query and demo-control endpoints |
| 3. Detection rule | Delivered | Background reconciler every 5 s; demo grace period 15 s |
| 4. Agent analysis | Delivered | Rules engine by default; optional LLM path untested against a live key |
| 5. Policy-gated mock action | Delivered | Mock refund behind a six-rule gate and human approval |
| 6. Dashboard | Delivered | Operator console, not a final customer UI |
| 7. Demo + tests | Delivered | 13 scenarios, terminal backup demo |
| SDK, retry queue, provider sandbox, more domains | Not started | Roadmap |

**Known gaps**

- Refund settlement delay is not modelled; the mock settles instantly.
- No load, latency or concurrency testing.
- SQLite and an in-process polling loop; in-flight work is not durable across restarts.
- Static test key per tenant; no signed webhooks or rate limits.
- Keyword intent detection; real traffic needs a proper classifier.
- The 15-second grace period is a demo value.

**Open decisions**

- [ ] Is the submission a PPT only, or a working prototype as well?
- [ ] Which LLM provider is available, and at what cost and latency?
- [ ] Which actions may run automatically versus need approval? (default: approval)
- [ ] How are tenant auth, event signatures and rate limiting represented beyond the test key?

**Roadmap**

- **Next:** HMAC-signed webhooks, per-tenant rate limits, key rotation; payment provider sandbox (test mode); refund lifecycle initiated → pending → settled; small JS/Python SDK.
- **Later:** durable workflows and a queue, Postgres; observability, error tracking and webhook infra to evaluate; more verticals (delivery, account access, outages, cancellations); preventive recommendations from recurring incidents, with no automatic code changes.
