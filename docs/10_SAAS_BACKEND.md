# Backend contract for the SA02 SaaS UI

Start from the repository root with `python -m pip install -r requirements.txt` and
`python -m uvicorn backend.app.main:app --reload`. The schema initializes on startup.
The FastAPI API reference is at `/docs`.

## Operator workspace

Use the existing same-origin proxy and keep the tenant operator key on the server.
Use a configured `SA02_DEMO_KEY` for a shared environment. Apply operator
authentication at the proxy before forwarding requests to these routes.

| Request | UI data |
| --- | --- |
| `GET /workspace` | Full-tenant metrics, recent audit activity, workflow policy and integration metadata |
| `GET /incidents?state=&severity=&q=` | Tenant queue ordered by last update, with optional filters and incident or checkout reference search |
| `GET /incidents/{id}` | Evidence, analysis, policy, audit, action history and allowed operations |
| `POST /incidents/{id}/approve` | Send `proposal_version` from the last detail response, then refetch detail and metrics. A stale review returns HTTP 409. |
| `POST /incidents/{id}/escalate` | Queue a case for human review. The optional `note` explains the escalation. |
| `POST /events` | Server-to-server merchant event ingestion using the existing event contract |

Workspace counts cover all recorded tenant incidents. Open includes confirmed
cases awaiting approval, executing recovery or escalated to humans, so counts
overlap. Provider reachability describes the simulator. The model flag describes
configuration and incident analysis reports the engine that actually ran.

## Customer demo

Set `APP_ENV=demo`, `SA02_STOREFRONT_DEMO_ENABLED=true` and
`SA02_STOREFRONT_ADMIN_KEY` to an independent server-side value. The storefront
is disabled by default and unavailable in production. Keep the admin key on the
operator server. These controls are for a trusted demo deployment.

1. Load `GET /storefront/product`.
2. An operator can set the scenario with `PUT /storefront/scenario`, using
   `X-Demo-Admin-Key` and `{"scenario":"order_write_skipped"}`. Use `normal` to restore fulfillment.
3. Send `POST /storefront/checkouts` with `{"sku":"demo-headphones"}` to record
   a simulated payment. The response includes `checkout_id` and `checkout_token`.
4. Read `GET /storefront/checkouts/{checkout_id}` and send
   `POST /storefront/checkouts/{checkout_id}/support` with `{"message":"Where is my order?"}`.
   Both require `Authorization: Bearer <checkout_token>`. Treat the token as a
   credential and keep it out of links, logs and analytics.
5. Wait for the background detector or call `POST /storefront/reconcile` with the admin key.
   Manual reconciliation observes the same grace period. A request for human
   support queues a case locally and returns its actual state.

Use the response's `mode: simulation` to label payment, checkout and recovery.
This backend currently uses the mock payment provider and the existing
rule-based or configured model investigation. Razorpay and LangGraph will be
separate integration work.
