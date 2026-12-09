# Qubix Prototype 1

The original Qubix design now connects to the FastAPI MVP.

## Start on Windows

Terminal 1, from the repository root:
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Terminal 2:
```powershell
cd frontend
npm ci
npm start
```

Open http://127.0.0.1:3000. Alternatively, FastAPI alone serves this UI at
http://127.0.0.1:8000/prototype/ (keep the trailing slash).
The original incident console remains at http://127.0.0.1:8000/.

The Node server proxies /api/* to http://127.0.0.1:8000, so there is no browser CORS setup.
Override BACKEND_URL and PORT in the Node process environment if necessary.
The backend-only prototype uses same-origin API routes directly.
The default demo key is demo-key-123; a custom demo key can be passed as ?key=...
This is a local mock demonstration, not production authentication.

## Working features

- Conversations: customer reference, free text, quick order/refund/human requests, real backend replies, case IDs and states.
- Incidents: mock scenarios, grace-period fast-forward, provider outage/recovery, incident evidence, actual analysis engine/fallback, policy sources, approval, escalation and audit.
- Overview: counts derived from the current backend incident list.
- Reset clears incidents and chat; request failures appear in a visible status region.

All payment/provider/refund actions are mocked. No real money moves. Rules are the default analysis engine; configuring an LLM does not guarantee it was used.
Firebase is not needed or loaded. Account authentication, a workflow editor, external notifications and production analytics are outside this prototype.

## Demo

1. Incidents tab: select missing-order scenario, Simulate event, then Fast-forward & detect.
2. Open the incident. Review evidence/policy and approve a mock refund.
3. Conversations tab: use the default customer reference and Track an order. The reply should reference the resolved case.
4. Reset. Create another missing-order incident. Request human support in chat and see the case escalate.
5. Overview tab: inspect the counts. Reset clears them.
6. Optional: high-value failure escalates; provider outage parks verification until restoration and another detection run.

## Checks

From repository root:
```powershell
.\.venv\Scripts\python.exe -m pytest -q
node --test tests/frontend.test.cjs tests/prototype.test.cjs
```

CI also installs Playwright/Chromium and runs tests/prototype.browser.cjs against both real servers.
Browser test screenshots are uploaded as a workflow artifact.
