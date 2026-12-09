# MVP handoff, reset, and analysis status fixes

- Customer requests for a human now escalate an open case, reuse an already escalated case, and create a new handoff for a closed case.
- The console clears stale incidents/details/chat on reset and ignores late detail responses. HTTP, network, timeout, and unreadable-response errors appear in the visible status region.
- The health endpoint reports configured_agent_engine, not a claim that a provider call succeeded. Each incident's analysis.engine reports the actual engine. fallback_used and fallback_reason explain a failed AI call without exposing provider error content.
- Payments and refunds remain mocked.

## Checks
Run from the repository root:
```powershell
python -m pytest -q
node --test tests/frontend.test.cjs
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

GitHub Actions runs the Python regression suite and isolated frontend logic tests on pushes to main/codex branches and on pull requests. These frontend tests use a stub DOM; they do not replace a real browser smoke test.

Manual smoke test:
1. Reset; create a silent failure; fast-forward; inspect the incident and its actual engine.
2. Ask for a human using the same customer reference. Confirm the same incident escalates. Repeat and confirm no duplicate case.
3. Reset while an incident is selected. Confirm feed/details/chat clear.
4. Use an invalid demo key in the URL query (?key=wrong). Confirm readable errors.
5. Test normal approval separately after reset and confirm a resolved mock outcome.

Local process execution was unavailable during this change because the Windows tool helper failed before starting a process. Four isolated frontend behavior checks passed in the orchestration runtime; Python, GitHub CI, and real browser outcomes must be reported separately. Live LLM/provider behavior remains unverified.
