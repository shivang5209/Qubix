# PPT-ready Text

## Slide 1 — Title
**Proactive Agentic Customer Support**
Fixing customer problems before customers have to complain. SA02 · Team Qubix

## Slide 2 — Problem
- The customer sees a symptom: "money deducted, no order".
- The evidence is spread across the company's systems: payment status, order state, timestamps.
- Many failures are **silent**: nothing errors, the expected outcome just never happens.
- Today the customer must notice, complain, repeat details and wait while an agent joins the records together.

## Slide 3 — Solution
An API-first support layer that:
1. **Detects** customer-impacting failures from business events, not just error logs
2. **Verifies** with the source of truth (payment provider) before believing anything
3. **Investigates** with minimal, authorised context and the company's own policy
4. **Resolves** through policy-gated, approved, idempotent actions, or **escalates** with evidence
5. **Answers** the customer's query with their actual case, as a chatbot

## Slide 4 — How it works
Events → validate & dedupe → reconciliation rules → verify with provider → agent explains + recommends → company policy gate → human approval → verified mock action → audit + customer message

## Slide 5 — Innovation
- **Proactive, not reactive:** the case exists before the customer writes in
- **Catches silent failures** by reconciling business outcomes, not scanning error logs
- **Safe agentic AI:** rules decide that something is wrong, AI explains it, the company and a human decide what happens to money
- **Verify → idempotency key → act → verify** on every action
- **Configurable per company:** grace periods, allowed actions, approval gates, escalation limits

## Slide 6 — Measured results (210 scripted cases, real pipeline, mocked provider)
- **120 / 120** silent failures and double charges detected
- **0 / 90** false alarms on healthy flows, including retry-then-success and late orders
- **0** duplicate refunds, even with **390** replayed webhooks and a second approval click on every case
- **30 / 30** refunds correctly skipped when the order appeared just before approval
- **60 / 60** customer chats answered with the case we had already found
- **20 / 20** cases parked safely during a payment-provider outage, all recovered
- 42 backend + 5 frontend tests, all running on every push

*Scripted cases, not production accuracy.*

## Slide 7 — Honest scope
Mocked: payment provider, refunds, shop events. Rules engine by default; LLM optional. Not measured: production accuracy, cost savings, customer satisfaction.

## Slide 8 — Roadmap
Real payment sandbox (Razorpay/Stripe test mode) · signed webhooks + rate limiting · durable queue · SDK for event emission · more verticals (delivery, account access, cancellations) · prevention insights from recurring incidents

**One-line pitch:** An API-first agentic support layer that finds customer-impacting failures from business events, investigates with authorised context, and resolves them under company policy before customers need to complain.
