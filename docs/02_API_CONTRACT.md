# API Contract

Base URL (local): `http://localhost:8000` · Interactive docs: `http://localhost:8000/docs`

All endpoints except `/`, `/health` and `GET /demo/scenarios` need header `X-API-Key`.
Demo key: `demo-key-123` → tenant `demo_shop` (**test-only key**).

## Event intake

### `POST /events` → `202`

```json
{
  "event_id": "evt_demo_001",
  "event_type": "payment.succeeded",
  "occurred_at": "2026-12-09T13:00:00Z",
  "tenant_id": "demo_shop",
  "transaction_ref": "txn_demo_123",
  "order_ref": "order_demo_456",
  "customer_ref": "cust_demo_789",
  "amount": 1499,
  "currency": "INR",
  "provider_status": "success",
  "error_code": null,
  "duration_ms": 850,
  "correlation_id": "corr_demo_001"
}
```

`event_type`: `payment.succeeded` | `payment.failed` | `order.created`

| Response | Meaning |
|---|---|
| `202 {"status":"accepted"}` | Stored and applied |
| `202 {"status":"duplicate_ignored"}` | Same `event_id` seen before (webhook replay) |
| `401` | Missing or invalid key |
| `403` | `tenant_id` does not match the key |
| `422` | Invalid shape, **or any field outside the allowlist** (e.g. `card_number`) |

## Incidents

### `GET /incidents?state=awaiting_approval` → list of incidents

### `GET /incidents/{id}` → incident + audit trail

```json
{
  "id": "inc_3f9a1c2b",
  "type": "ORDER_NOT_CREATED_AFTER_PAYMENT",
  "severity": "high",
  "state": "awaiting_approval",
  "transaction_ref": "txn_demo_123",
  "order_ref": "order_demo_456",
  "customer_ref": "cust_demo_789",
  "amount": 1499,
  "evidence": {
    "order_found": false,
    "grace_period_seconds": 15,
    "payment_confirmed_at": "2026-12-09T13:00:00+00:00",
    "provider_verified_status": "succeeded"
  },
  "analysis": {
    "explanation": "Payment txn_demo_123 of 1499 INR was confirmed ... silent failure ...",
    "recommended_action": "mock_refund",
    "confidence": 0.9,
    "engine": "rules",
    "policy_sources": ["refund_policy.md § Payment captured but order not created"]
  },
  "policy_decision": {
    "decision": "require_approval",
    "action": "mock_refund",
    "reasons": ["company policy requires approval for 'mock_refund'"]
  },
  "outcome": null,
  "audit_log": [{"ts": "...", "actor": "detector", "step": "incident_detected", "detail": {}}]
}
```

Incident types: `ORDER_NOT_CREATED_AFTER_PAYMENT`, `DUPLICATE_PAYMENT`, `CUSTOMER_REPORTED`.

### `POST /incidents/{id}/approve` body `{"actor": "support_lead@demo_shop"}`
Runs the verified, idempotent mock action. `409` if not `awaiting_approval`; `503` if the provider is unreachable (incident parked as `verification_pending`).

### `POST /incidents/{id}/escalate` body `{"actor": "...", "note": "..."}`

## Customer support (SA02 chatbot)

### `POST /support/query`

```json
// request
{"customer_ref": "cust_demo_789", "message": "My money was deducted, where is my order?"}
// response
{
  "reply": "Thanks for reaching out. About payment txn_demo_123: we found the problem and a refund is waiting for our support lead's approval.",
  "intent": "missing_order",
  "case_id": "inc_3f9a1c2b",
  "case_state": "awaiting_approval",
  "proactively_detected": true,
  "kb_sources": [{"doc": "support_faq.md", "section": "Money deducted but no order", "text": "..."}]
}
```

## Demo controls (MOCK — would not exist in production)

| Endpoint | Purpose |
|---|---|
| `GET /demo/scenarios` | List scenarios |
| `POST /demo/scenarios/{name}` | `happy_path`, `silent_failure`, `retry_success`, `duplicate_payment`, `high_value_failure`, `replay_last` |
| `POST /detection/run?fast_forward_seconds=60` | Run the reconciler now, simulating time passing past the grace period |
| `POST /demo/gateway?reachable=false` | Simulate the payment provider going down / coming back |
| `POST /demo/reset` | Wipe demo data |
| `GET /health` | Provider reachability and agent engine (`rules` / `llm`) |
