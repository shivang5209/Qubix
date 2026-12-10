# System Test Report — 10 Dec 2026

**Method:** the real FastAPI server, the real background detector (15 s grace period, 5 s interval) and a real
headless Chromium browser clicking through the Qubix app (`/prototype/`) and the operator console (`/`), on desktop (1440×900)
and mobile (390×844). Run in two modes:

- **Rules mode:** no AI key.
- **AI mode:** the backend points at a local fake server that speaks the same OpenAI-compatible protocol as Ollama Cloud,
  so the full AI path (HTTP call, facts, history, grounding check, UI labels) is exercised without a real key.

Journey tested: first view → chat ("hi", refund policy) → simulate *payment succeeded, order missing* → wait for automatic
detection (no fast-forward) → open the incident → approve the mock refund → customer asks *"My money was deducted, where is
my order?"* → overview → mobile layout → operator console.

## Issues found and fixed

| # | Issue | Impact | Fix |
|---|---|---|---|
| 1 | The floating case-status label covered the chat's **Send** button; the top label covered the assistant header | Clicking Send did nothing (only Enter worked) | Labels moved outside the chat card and made click-through |
| 2 | First screen stayed on "Connecting to the backend…" after connecting | Looked broken to a first-time visitor | Status changes to "Live demo connected…" |
| 3 | "What is your refund policy?" opened a human-review case | Wrong behaviour; inflated the overview counts | New `faq` intent answers from the knowledge base without a case |
| 4 | "hi" got "Could you tell me a bit more about the problem…" | Cold first impression | Friendly greeting that says what the assistant can do |
| 5 | Money shown as `1499.0`; resolved reply repeated the transaction ID | Looked unfinished | `₹1,499.00` everywhere; one clear sentence |
| 6 | After "Simulate event", 15 s of silence before the incident appeared | Looked like nothing happened | Status explains the grace period and the Fast-forward option |
| 7 | No feedback while waiting for a reply | AI replies take seconds | "Typing…" bubble; each reply labelled *AI reply · model* or *Standard reply* |

## Results after fixes

| Check | Rules mode | AI mode |
|---|---|---|
| JavaScript errors | 0 | 0 |
| Incident detected automatically after simulate | 17 s | 20 s (includes AI analysis) |
| Full journey completes (detect → approve → chat answers with the case) | ✅ | ✅ |
| Chat labels the reply source correctly | ✅ Standard reply | ✅ AI reply · model |
| Mobile: no horizontal scroll | ✅ (390 px) | — |

Automated: 42 backend tests and 5 frontend tests pass; scripted evaluation unchanged (see `10_EVALUATION_RESULTS.md`).

## Not yet tested

- A real Ollama Cloud model (needs the team's key: run `python scripts/check_llm.py --models`)
- Real AI latency under a slow network (the timeout is 25 s, then the standard reply is used)

## Further improvements (not done)

1. Replace the generic marketing sections below the demo ("Workflows on autopilot", "Everything connected") with the
   SA02 story and the measured results. Judges read those as filler.
2. Plain-language incident detail: "Needs approval" instead of `require_approval`, "Analysed by: AI" instead of
   "Actual analysis: llm".
3. Hide the "Demo customer reference" field behind a small "demo settings" toggle; it confuses first-time users.
4. A small timeline on the incident (paid → grace period → detected → approved → refunded) would make the story visual.
