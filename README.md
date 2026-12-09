# SA02 — Proactive Agentic Customer Support

> Spectrum Hackathon · Smart Automation & Agentic AI · Team **Qubix**

**Problem statement (SA02):** *Develop an AI chatbot capable of understanding customer queries, retrieving information, resolving common issues and escalating complex cases.*

**Our take:** the best support ticket is the one the customer never has to raise. We built an API-first support layer that
**spots customer-impacting failures from business events** (e.g. *payment succeeded, but no order was created*),
**verifies** them with the payment provider, has an **agent explain** the problem against company policy,
and **resolves** it through **policy-gated, human-approved, idempotent actions**, or **escalates** with evidence.
When the customer does write in, the chatbot already knows their case.

> ⚠️ **MVP status:** working prototype. Payment provider, refunds and shop events are **mocked**. No real money moves.
> See [what is mocked](docs/07_ASSUMPTIONS_AND_ROADMAP.md).

> **Scope note:** proactive incident detection is **our proposed extension** of the SA02 brief, not wording from the organizers.
> To stay directly aligned with SA02, the customer-facing support query path (understand → retrieve → resolve → escalate) is kept alongside it.

## The problem

Customers see a *symptom* (money deducted, order missing). The company's systems hold the *evidence* (payment status, order state, timestamps, logs), but a support agent usually has to connect those records by hand after the customer complains, repeats themselves and waits.

- Error logs alone are not enough. Systems can fail **silently**, where the expected business outcome simply never happens.
- Not every edge case can be anticipated, so detection starts from *expected outcomes* (a successful payment should have an order), not only from errors.
- Some problems can be fixed through existing APIs; architectural defects need a developer. The agent resolves the former and escalates the latter with evidence.
- Each company sets its own policies, allowed actions and human-approval limits.

**Core hypothesis (not yet validated with real customers):** a configurable incident-resolution layer that detects customer-impacting failures, investigates them, and either runs safe authorized workflows or escalates with useful evidence would benefit companies.

---

## Quick start

```bash
git clone https://github.com/shivang5209/Qubix.git && cd Qubix
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
uvicorn backend.app.main:app --reload
```

- Console: **http://localhost:8000**
- API docs (Swagger): **http://localhost:8000/docs**
- Demo key: `X-API-Key: demo-key-123` (test-only)

Run tests: `python -m pytest -q` → **13 passed**
Terminal demo (server must be running): `python scripts/demo_cli.py`

Optional: `export ANTHROPIC_API_KEY=...` (and `pip install anthropic`) to let an LLM write the explanations. Without it, a deterministic rules engine is used.

## How it works

```mermaid
flowchart LR
    A[Shop events<br/>payment / order] --> B[Ingest<br/>auth · allowlist · dedupe]
    B --> C[Reconcile<br/>rules]
    C --> D[Verify with<br/>payment provider]
    D --> E[Agent<br/>explain + recommend]
    E --> F{Company<br/>policy}
    F -->|approve| G[Verify → idempotent<br/>mock refund → verify]
    F -->|escalate| H[Human team<br/>with evidence]
    G --> I[Audit + customer message]
    J[Customer chat] --> K[Find case / KB] --> I
```

## SA02 coverage

| SA02 requirement | Implementation |
|---|---|
| Understand customer queries | `POST /support/query` — intent detection |
| Retrieve information | Company policy/FAQ search + customer's case lookup |
| Resolve common issues | Policy-gated, verified, idempotent (mock) refund |
| Escalate complex cases | High-value, low-confidence or unknown → human, with evidence |
| **+ Proactive detection** | Silent failures found before the customer complains |

## Demo scenarios (all tested)

| Scenario | Result |
|---|---|
| Payment + order | No incident |
| Payment succeeded, order missing | Incident → agent recommends refund → approval → resolved |
| Payment failed then retry succeeded | No false alarm |
| Same webhook sent twice | Ignored; one incident, one refund |
| Same order charged twice | `DUPLICATE_PAYMENT` on the second charge |
| Amount above INR 5000 | Escalated to a human, no automated action |
| Payment provider down | `verification_pending`, resumes automatically |
| Order arrives just before approval | Dismissed, no refund |
| Customer: *"Money deducted, where is my order?"* | Linked to the existing case |
| Customer reports something we didn't see | New case, escalated |

## Safety by design

- **Rules detect, AI explains, company + human decide.** The LLM never decides that money moves.
- **Verify before acting:** order and payment are checked again right before any action.
- **Idempotent everywhere:** event IDs, one incident per failure, one action per incident.
- **Minimal data:** only allowlisted event fields; card numbers, OTPs, etc. are rejected (HTTP 422).
- **Full audit trail** of detection, analysis, policy decision, approval, action and outcome.
- **Never ingested:** OTPs, card PAN/CVV, passwords, API secrets, full payment credentials or unredacted personal data. Hosts send only permitted identifiers; the agent fetches any extra context on demand through narrowly scoped, tenant-authorized connectors.
- **Fail safe:** if the payment provider can't be reached, the case is `verification_pending`, never assumed paid or unpaid.
- **No auto code changes:** the agent may recommend preventive fixes, but never edits production code.

## Evaluation (proposed, not yet measured)

We have **not** measured production accuracy, cost reduction or customer satisfaction, and make no such claims. Metrics to track on scripted cases:

- Silent-failure detection rate
- False positives after successful retries
- Detection latency (event → incident) and time to a recommendation
- Duplicate event / action prevention
- Share of recommendations grounded in retrieved policy
- Human-escalation accuracy for uncertain or unsafe cases

## Open decisions

1. Is the submission a PPT only, or a working prototype as well? (unanswered)
2. Which LLM provider is available, and with what cost and latency limits?
3. Which actions may run automatically versus require approval? (default: mock action or approval)
4. What grace period is safe, and how does the demo speed up the wait?
5. How are tenant auth, event signatures and rate limiting represented beyond the test key?

Full details: [07 Assumptions & roadmap](docs/07_ASSUMPTIONS_AND_ROADMAP.md).

## Repository layout

```
backend/
  app/
    main.py            FastAPI routes + background reconciler
    schemas.py         Event & request contracts
    ingest.py          Idempotent, order-aware ingestion
    detection.py       Reconciliation rules + incident pipeline
    agent.py           Explanation + recommendation (rules / optional LLM)
    policy.py          Per-company policy gate
    actions.py         Approve / escalate, verify-before-act, mock refund
    support.py         Customer query path (chatbot)
    gateway.py         MOCK payment provider
    state_machine.py   Incident lifecycle
    mock_scenarios.py  MOCK shop event generator
    static/index.html  Incident console
  knowledge/           Sample refund policy + FAQ
docs/                  Research, architecture, API, state machine, tests, demo, pitch, roadmap
scripts/demo_cli.py    Terminal demo
tests/test_flows.py    End-to-end scenario tests
```

## Documentation

| Doc | Contents |
|---|---|
| [00 Research handoff](docs/00_RESEARCH_HANDOFF.md) | Problem research and first-principles findings |
| [01 Architecture](docs/01_ARCHITECTURE.md) | Flow, components, design principles |
| [02 API contract](docs/02_API_CONTRACT.md) | Endpoints, payloads, error codes |
| [03 State machine & policy](docs/03_STATE_MACHINE_AND_POLICY.md) | Incident lifecycle and approval gates |
| [04 Test plan](docs/04_TEST_PLAN.md) | Scenarios, results, gaps |
| [05 Demo script](docs/05_DEMO_SCRIPT.md) | Click-by-click demo with talking points |
| [06 Pitch text](docs/06_PITCH_PPT_TEXT.md) | Slide-ready problem / solution / innovation |
| [07 Assumptions & roadmap](docs/07_ASSUMPTIONS_AND_ROADMAP.md) | What is mocked, what is unverified, what is next |

## Team Qubix

| Member | Role |
|---|---|
| Shivang | Backend lead, AI pipeline, pitch |
| Satish | Backend support, QA, repo management |
| Vishakha | Frontend, design system |
| Vaishnavi | Frontend, dashboard and integration |
