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

**Windows, one click:** double-click `start-qubix.bat` (needs Python 3.10+ and Node.js). It starts the backend and the web app and opens **http://127.0.0.1:3000**. Sign in to the dashboard with the demo operator key `demo-key-123`.

**AI model:** DeepSeek V4.1 Flash via your Ollama key (`OLLAMA_API_KEY` in `.env`). Token-lean by design: Ollama native API with thinking off, compact prompts, ~200-token answers, cached briefs, a daily token budget (`SA02_LLM_DAILY_TOKEN_BUDGET`, default 200k) and per-feature switches (`SA02_AI_FEATURES`). Usage shows on the Integrations page.

**AI insights (Ollama-ready):** the Overview shows a 2-line situation summary with tips, and every incident gets a 2-line AI brief with next-step tips. Built from real case data; with `OLLAMA_API_KEY` in `.env` the AI words it, and any line citing numbers or IDs not in the data falls back to the rules engine. Cached, so polling does not re-call the AI.

**Node.js SDK:** shops integrate with two calls (`paymentSucceeded`, `orderCreated`). Source in [`sdk/node`](sdk/node); downloadable from the website's Developers section. Rebuild downloads with `python scripts/build_sdk.py`.

**Share it online (Firebase):** the web app is hosted on Firebase and talks to your laptop through a free tunnel. One-time `deploy-firebase.bat`, then `start-qubix-public.bat` before each demo prints the share link and a fresh operator key. Details: [docs/13_HOSTING.md](docs/13_HOSTING.md).

**Manual setup:**

```bash
git clone https://github.com/shivang5209/Qubix.git && cd Qubix
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
uvicorn backend.app.main:app --reload
```

Then open:

| What | URL |
|---|---|
| **Qubix app (branded frontend)** | **http://localhost:8000/prototype/** (keep the trailing slash) |
| Incident console (operator view) | http://localhost:8000 |
| API docs (Swagger) | http://localhost:8000/docs |

Demo key: `X-API-Key: demo-key-123` (test-only). The frontend can also run on its own Node server: see [frontend/README.md](frontend/README.md).

| Check | Command | Result |
|---|---|---|
| Backend tests | `python -m pytest -q` | **42 passed** |
| Frontend tests | `node --test tests/frontend.test.cjs tests/prototype.test.cjs` | **5 passed** |
| Scripted evaluation | `python scripts/evaluate.py` | see [results](docs/10_EVALUATION_RESULTS.md) |
| Terminal demo | `python scripts/demo_cli.py` (server running) | full story in the terminal |

All of these run automatically on every push (GitHub Actions: *MVP checks*).

### Optional: turn on AI replies (Ollama, or any OpenAI-compatible provider)

The app works fully without AI. With a key, the chatbot writes conversational replies and the agent writes incident explanations.

```powershell
copy .env.example .env          # macOS/Linux: cp .env.example .env
# open .env and paste your key:  OLLAMA_API_KEY=...
python scripts/check_llm.py --models   # confirms the key works and lists usable models
# optional: pick a model in .env:      SA02_LLM_MODEL=<one from the list>
uvicorn backend.app.main:app --reload  # restart; the app header shows "AI on"
```

Also supported: local Ollama (no key), any OpenAI-compatible API, Anthropic. See [.env.example](.env.example).

**How the AI is kept safe:** rules still decide what happens to a case; the AI only writes the words, using the customer's real case facts and the FAQ. A grounding check rejects any reply that mentions a refund ID, reference or amount not in the facts. If the AI is slow, down or fails the check, the standard reply is used and labelled as such. The key stays on the server and is never sent to the browser.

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

## Measured results (scripted evaluation)

210 synthetic cases with known expected outcomes, run through the real API by [`scripts/evaluate.py`](scripts/evaluate.py). Full report: [10 Evaluation results](docs/10_EVALUATION_RESULTS.md).

| Metric | Result |
|---|---|
| Silent failures and double charges detected | **120 / 120** |
| False alarms on healthy flows (normal, retry-then-success, late order) | **0 / 90** |
| Correct routing (needs approval vs. escalate to human) | **100%** |
| Replayed webhooks ignored | **390 / 390** |
| Duplicate refunds | **0** |
| Order appeared before approval → refund correctly skipped | **30 / 30** |
| Customer chat linked to the case we had already found | **60 / 60** |
| Payment provider down → parked, not guessed / recovered | **20 / 20** / **20 / 20** |
| Event ingestion, p50 | ~2–3 ms (in-process) |

**Scope:** scripted cases, mocked payment provider, one process. These show the logic behaves as designed. We make **no** claims about production accuracy, cost reduction or customer satisfaction.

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
    llm.py             Optional AI client: Ollama, OpenAI-compatible, Anthropic
    policy.py          Per-company policy gate
    actions.py         Approve / escalate, verify-before-act, mock refund
    support.py         Customer query path (chatbot)
    gateway.py         MOCK payment provider
    state_machine.py   Incident lifecycle
    mock_scenarios.py  MOCK shop event generator
    static/index.html  Incident console
  knowledge/           Sample refund policy + FAQ
frontend/              Branded Qubix app (also served by FastAPI at /prototype/)
landing-preview/       Archived standalone landing-page drafts (not used by the MVP)
docs/                  Research, architecture, API, state machine, tests, demo, pitch, evaluation, Q&A
scripts/demo_cli.py    Terminal demo
scripts/evaluate.py    Scripted evaluation → docs/10_EVALUATION_RESULTS.md
tests/                 Backend scenario tests + frontend and browser checks
.github/workflows/     CI: tests + evaluation on every push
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
| [08 Implementation status](docs/08_LOCAL_IMPLEMENTATION_STATUS.md) | What the latest implementation pass changed |
| [09 MVP fixes](docs/09_MVP_FIXES.md) | Fixes made after the first build |
| [10 Evaluation results](docs/10_EVALUATION_RESULTS.md) | Measured results on 210 scripted cases |
| [11 Judge Q&A](docs/11_JUDGE_QA.md) | Likely questions with short answers |
| [12 System test report](docs/12_SYSTEM_TEST_REPORT.md) | Real browser test: issues found and fixed |
| [13 Hosting](docs/13_HOSTING.md) | Frontend on Firebase, server on your laptop via tunnel |

## Team Qubix

| Member | Role |
|---|---|
| Shivang | Backend lead, AI pipeline, pitch |
| Satish | Backend support, QA, repo management |
| Vishakha | Frontend, design system |
| Vaishnavi | Frontend, dashboard and integration |
