# Qubix SaaS frontend

The Node server serves the landing page at `/`, the operator workspace at
`/dashboard`, and the customer storefront at `/demo`. The workspace links
to incidents, automations, integrations, and protected demo controls.

## Start the connected demo

Start FastAPI and Node in separate terminals from the repository root. Use
independent values for the operator and demo-admin keys, and use the same
values in both terminals.

Backend terminal:

```powershell
$env:SA02_DEMO_KEY = '<operator-key>'
$env:SA02_STOREFRONT_ADMIN_KEY = '<demo-admin-key>'
$env:APP_ENV = 'demo'
$env:SA02_STOREFRONT_DEMO_ENABLED = 'true'
python -m pip install -r requirements.txt
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Frontend terminal:

```powershell
$env:SA02_DEMO_KEY = '<operator-key>'
$env:SA02_STOREFRONT_ADMIN_KEY = '<demo-admin-key>'
npm --prefix frontend start
```

Open http://127.0.0.1:3000 and use the operator key at the dashboard sign-in
screen. In **Demo controls**, select **Skip merchant order creation**, then
open the customer demo and simulate a checkout. After the grace period,
review the incident in the dashboard and ask customer support for its status.

The frontend listens on loopback. The same-origin proxy keeps operator and
checkout credentials behind HTTP-only cookies. Set
`SA02_SECURE_COOKIES=true` when serving through HTTPS. This shared-key
operator session is for a controlled demo. A shared deployment needs its
own operator identity and access controls.

The [backend contract](../docs/10_SAAS_BACKEND.md) describes the incident,
checkout, and support endpoints. Payment and recovery use the labeled
simulation. Razorpay Test Mode and LangGraph remain pending. Override
`BACKEND_URL` and `PORT` in the frontend environment if needed. There is
no frontend build step.

## Earlier prototype

The earlier operator and conversation demo is at http://127.0.0.1:3000/index.html
and http://127.0.0.1:8000/prototype/. FastAPI serves the original incident
console at http://127.0.0.1:8000/. Keep the backend and legacy prototype on a
trusted local network.

## Checks

From the repository root:

```powershell
python -m pytest -q
node --test tests/frontend.test.cjs tests/prototype.test.cjs
```

GitHub CI installs Playwright and Chromium, then runs
`node tests/prototype.browser.cjs` to check both frontends against FastAPI.


## Audit analytics

Sign in and open **Analytics** at `/dashboard/analytics`. The report defaults to the last
30 UTC dates, including today. Use the date fields to choose up to 90 inclusive dates.
CSV includes one total row and daily rows for the displayed period. Resolution time
uses the original case opening and is blank in CSV when there are no valid samples.
Payments remain simulated. The dashboard counts verified mock refunds, not approvals.
Legacy audit rows with no reliable tenant association are excluded and counted in
the backend startup log; the migration preserves the original rows.

The same FastAPI and Node processes can run on one server. Set `SA02_DB` to an absolute
SQLite path on persistent local storage, keep FastAPI on loopback, and serve the Node
frontend through your HTTPS reverse proxy with `SA02_SECURE_COOKIES=true`. On AWS, an
attached persistent volume on a single instance can hold the database. No extra queue
or worker is required. Demo reset clears reportable demo history along with the audit log.
