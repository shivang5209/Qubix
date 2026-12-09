# Mocked Behaviour, Assumptions and Roadmap

## What is mocked

| Component | Reality in MVP |
|---|---|
| Shop payment/order services | `mock_scenarios.py` emits events through the real ingestion path |
| Payment provider | `gateway.py`: reads our own payments table; up/down switch |
| Refunds | In-memory ledger; settle instantly; **no money moves** |
| Customer notification | Message text is generated and stored; nothing is sent |
| Authentication | One static test key per tenant; no signatures |
| Knowledge base | Two sample markdown files written for the demo |

## Unverified assumptions

- Companies would adopt an external layer that receives their payment/order events (customer discovery not done).
- 15-second grace period is a demo value. Real values depend on each company's order pipeline.
- Keyword intent detection is enough for the demo; real traffic needs an NLU/LLM classifier.
- LLM mode (`ANTHROPIC_API_KEY`) has not been tested against a live key; it falls back to rules on any error.

## Known limitations

- SQLite + in-process polling loop; not durable across restarts for in-flight work.
- Single process; no horizontal scaling.
- Dashboard is an operator console, not the final customer-facing UI.

## Roadmap

**Next (post-hackathon)**
- HMAC-signed webhooks, per-tenant rate limits, key rotation
- Payment provider sandbox integration (test mode only)
- Refund lifecycle: initiated → pending → settled, with polling
- Small JS/Python SDK for emitting events

**Later**
- Durable workflows (e.g. Temporal), queue (e.g. SQS/Kafka), Postgres
- Observability (OpenTelemetry), error tracking (Sentry), webhook infra (Svix) — to be evaluated
- More verticals: delivery mismatch, account access, outages, cancellations
- Prevention: cluster recurring incidents and recommend engineering fixes (no automatic code changes)
