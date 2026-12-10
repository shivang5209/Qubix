# Judge Q&A — likely questions, short answers

Keep answers under 30 seconds. Lead with the answer, then one piece of proof.

## The idea

**Q: SA02 asks for a chatbot. Why did you build incident detection?**
We built both. The chatbot understands the query, retrieves the customer's case and the policy, resolves or escalates, as SA02 asks (`POST /support/query`). Our addition is that for the most common complaint, *"money deducted, no order"*, the case already exists before the customer writes in, so the bot gives a specific answer instead of "please share your order ID".

**Q: Isn't this just a monitoring tool like Sentry or Datadog?**
No. Those watch for *errors*. Our main case has no error: payment succeeds, the order is silently never created. We reconcile *business outcomes* (paid but no order), verify with the payment provider, then act on it under the company's policy and talk to the customer. Monitoring tools stop at an alert to an engineer.

**Q: Who is the customer?**
Any business taking online payments where the payment and the order live in different systems: e-commerce, food delivery, ticketing, subscriptions. The buyer is the head of support or payments operations.

**Q: Is the problem real?**
Paid-but-no-order is a familiar complaint wherever payments and orders run in separate systems. We have **not** done customer interviews yet. That's an honest gap and the first thing we'd do next.

## The AI

**Q: Where is the AI? It looks rule-based.**
On purpose. Rules decide *that* something is wrong, because that has to be exact and explainable. The agent explains *what* happened, recommends an action and cites the company policy it relied on. Plug in an LLM key and the explanation comes from the LLM. Its answer is checked against an allowlist of actions, and if it fails or answers outside the list, the system falls back to the rules engine and records that on the incident.

**Q: Why not let the LLM decide the refund?**
Because it's money. An LLM can be wrong with full confidence. So the LLM recommends, the company's policy gates it, a human approves, and the system re-checks the payment before acting. Large amounts (above INR 5000 in the demo) never get an automated action.

**Q: What stops prompt injection, e.g. a customer message telling the bot to refund them?**
Customer messages never reach the action path. The chatbot can only read a case and open or escalate one. Refunds come only from rule-detected incidents, after policy and human approval.

## Safety and correctness

**Q: What if the payment webhook arrives twice?**
Every event has an `event_id`. The second copy is ignored. In our evaluation, 390 / 390 replays were ignored and there were 0 duplicate refunds.

**Q: What if the order shows up a few seconds after you flag it?**
Two protections. A configurable grace period (15 s in the demo, minutes in production) stops us flagging slow orders. And just before any refund we re-check: if the order now exists, we cancel the refund. Evaluation: 30 / 30 correctly skipped.

**Q: What if the payment provider is down?**
We don't guess. The case goes to `verification_pending` and is re-checked automatically when the provider is back. Evaluation: 20 / 20 parked, 20 / 20 recovered.

**Q: What if two people click Approve at the same time?**
Each action has an idempotency key stored as a database primary key, so only one can ever run. A second approval gets HTTP 409. We have not load-tested concurrency, though.

**Q: Your results are 100%. Isn't that suspicious?**
They're scripted cases with known answers, so 100% means the logic does what we designed, not that it's perfect in production. Real-world accuracy depends on the company's data, and we say so in the report. The useful bit is the *zero*s: zero false alarms on retries and late orders, zero duplicate refunds.

## Privacy and security

**Q: Are you collecting sensitive payment data?**
No. Events accept only an allowlist of fields: references, status, amount, timestamps. Anything else, like card number, CVV or OTP, is rejected with HTTP 422. Tested 5 / 5.

**Q: How do companies authenticate?**
In the MVP, a per-company API key (test-only). Production next steps: HMAC-signed webhooks, key rotation, rate limits.

## Build and scale

**Q: What's real and what's mocked?**
Real: ingestion, validation, detection, the state machine, the policy engine, approvals, audit trail, chatbot, both UIs, tests, CI. Mocked: the payment provider, refunds (no money moves), shop events. All listed in `docs/07_ASSUMPTIONS_AND_ROADMAP.md`.

**Q: Will this scale?**
Not as-is: it's SQLite and a polling loop, which is right for a demo. The production design swaps in Postgres, a durable queue and workflow engine, and signed webhooks. The logic (rules, policy, idempotency keys) carries over unchanged.

**Q: How does a company integrate?**
Send three event types (`payment.succeeded`, `payment.failed`, `order.created`) as JSON to `POST /events`. That's usually a webhook from the payment provider plus one line in the order service. Policy (grace period, limits, approvals) is per company config.

**Q: How long until a real pilot?**
The next steps are a payment-provider sandbox (test mode), signed webhooks and the refund lifecycle (initiated → settled). That's the roadmap; we haven't estimated or started it.

## Business

**Q: How would you make money?**
Per resolved incident or per monthly event volume, sold to support or payments-ops teams. We haven't validated pricing. The value case is fewer tickets and faster refunds, which we haven't measured with a real company.

**Q: What would you do with one more week?**
Talk to five support or payments teams, connect a payment-provider sandbox, and measure ticket deflection on one real flow.
