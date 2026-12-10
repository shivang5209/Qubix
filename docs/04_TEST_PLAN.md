# Test Plan

Run: `python -m pytest -q` from the repo root. Tests use a temporary SQLite DB, no background loop, and the deterministic rules engine.

| # | Scenario | Expected | Test |
|---|---|---|---|
| 1 | No / wrong API key | 401 | `test_auth_required` |
| 2 | Event contains `card_number` | 422, rejected | `test_extra_sensitive_fields_rejected` |
| 3 | Payment + order (happy path) | No incident | `test_happy_path_no_incident` |
| 4 | Payment, no order, inside grace period | No incident yet | `test_grace_period_respected` |
| 5 | Payment, no order, after grace | Incident → awaiting approval → approve → resolved; second approve 409 | `test_silent_failure_approve_refund_resolves` |
| 6 | Payment fails, retry succeeds, order created | No false incident | `test_retry_success_no_false_incident` |
| 7 | Same webhook delivered twice | Second ignored; one incident | `test_duplicate_webhook_ignored` |
| 8 | Two payments for one order | `DUPLICATE_PAYMENT` on the second charge | `test_duplicate_payment_detected` |
| 9 | Silent failure above INR 5000 | Escalated to human, no action | `test_high_value_escalates` |
| 10 | Provider down during detection | `verification_pending`, then recovers | `test_gateway_down_parks_then_recovers` |
| 11 | Order arrives late, before approval | Approve → dismissed, no refund | `test_order_appears_before_approval_dismisses` |
| 12 | Customer asks after proactive detection | Reply links to existing case | `test_customer_query_finds_proactive_case` |
| 13 | Customer reports something not in telemetry | New case, escalated | `test_customer_query_without_signal_opens_case` |

**Status (10 Dec 2026):** the 13 scenarios above, plus validation, unsupported-action and human-handoff regressions added later: **42 / 42 backend tests passing** (incl. 12 for the optional AI mode, using a fake provider), **5 / 5 frontend tests passing**, browser check in CI.

**Scripted evaluation:** `python scripts/evaluate.py` runs 210 cases with known outcomes through the real API. Results: [10_EVALUATION_RESULTS.md](10_EVALUATION_RESULTS.md).

## Not yet covered (honest gaps)

- Refund that is initiated but settles later (the mock settles instantly)
- Load, latency and concurrency (two approvers clicking at once is guarded by the DB key, but not load-tested)
- Live LLM mode (code path exists; not tested against a real key)
- Real payment provider sandbox

## Proposed evaluation metrics (not yet measured)

Silent-failure detection rate on scripted cases · false positives after retries · detection latency (event → incident) · duplicate-action prevention · % of recommendations citing a policy source · escalation accuracy. **No production accuracy, cost or CSAT claims are made.**
