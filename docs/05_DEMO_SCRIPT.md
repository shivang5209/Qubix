# Demo Script (about 4 minutes)

Start: `uvicorn backend.app.main:app` → open `http://localhost:8000`. Click **Reset demo data** first.

| # | Click | Say |
|---|---|---|
| 1 | **happy path** → **Fast-forward 60s & run** | "Payment and order both arrive. Nothing to do. No noise." |
| 2 | **silent failure** | "Payment succeeds, but the order service silently fails. No error log anywhere. The customer has been charged and has nothing." |
| 3 | **Fast-forward 60s & run** (or wait ~15s for the background check) | "After the grace period, reconciliation notices the mismatch and opens `ORDER_NOT_CREATED_AFTER_PAYMENT`. Before that, it re-checked the payment provider, so it doesn't rely on a log line." |
| 4 | Click the incident | "The agent explains what happened, recommends a refund, and cites the company refund policy. Company policy says refunds need a human, so it waits for approval." |
| 5 | **Approve mock refund** | "Just before acting it re-checks the order and payment again, takes an idempotency key, runs the mock refund, then reads back the result. The audit trail records every step." |
| 6 | **replay last** → **Run reconciler now** | "The provider resends the same webhook. It's ignored. No second incident, no second refund." |
| 7 | Customer chat: *"My money was deducted, where is my order?"* | "This is the SA02 chatbot. The customer gets a specific answer straight away, because we already found and fixed it." |
| 8 *(optional)* | **high value failure** → run | "Above INR 5000, policy sends it to a human team with the evidence. The AI never moves large amounts." |
| 9 *(optional)* | Provider **Go down** → **silent failure** → run → **Come back** → run | "If we can't verify, we don't guess. It waits in verification pending, and resumes automatically." |

**Backup:** if the UI misbehaves, run `python scripts/demo_cli.py` for the same flow in the terminal, or show `/docs`.
