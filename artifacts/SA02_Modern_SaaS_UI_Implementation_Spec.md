# SA02 — Premium Minimal SaaS Frontend
## Landing page, white dashboard and connected components — implementation handoff

**Audience:** Claude / coding agent extending the existing MVP  
**Product:** Proactive agentic customer support and incident resolution platform  
**Design direction:** Light, restrained, professional enterprise SaaS  
**Scope:** Frontend implementation and integration with the existing SA02 backend

---

## 0. Instructions to the implementation agent

This is a redesign and integration specification, not a request to start a new application. Preserve the functioning MVP, payment adapter, incident detection, LangGraph workflow, existing routes and database.

Before editing:

1. Inspect the repository: framework, package manager, existing pages/routes, shared components, CSS, theme tokens, authentication, API client, data contracts and available tests.
2. Read `SA02_Research_and_MVP_Handoff.md` and `SA02_Razorpay_LangGraph_MVP_Integration_Spec.md` if they are available in the repository. The latter specifies the demo checkout, Razorpay Test Mode, silent failure, incident lifecycle and approval controls.
3. Map each proposed UI section below to the current implementation. Reuse existing APIs and components where equivalent. Do not create competing API surfaces or replace working backend features.
4. Keep the existing framework. If it is React/Next.js with Tailwind and shadcn/ui, reuse them; otherwise implement the same visual system using the current stack. Do not migrate frameworks just for this redesign.
5. Implement the landing page and working dashboard navigation first; then connect incident details and the demo flow; finally polish secondary sections.
6. Never invent real integration status, incident counts, customer logos, performance metrics, or agent execution history. Use a labelled fixture only where explicitly needed for a demo. Show unavailable states where functionality is absent.
7. Run the existing build, type checks and tests after changes. Report routes changed, component reuse, real data connections, demo-only behaviour and remaining gaps.

**Decisions:** The route names, tokens, exact layout, dimensions and copy below are proposed design defaults, not confirmed current codebase details. No live repository has been inspected when writing this specification. Adapt them after inspection. Use the existing product name/logo if available; do not create a permanent new brand name without approval.

---

## 1. Product context and UX goals

SA02 requires an intelligent customer support chatbot that understands queries, retrieves information, resolves common issues and escalates complex cases. Our approach adds proactive detection: businesses supply relevant events and authorised context through an API (SDK in the future), the backend detects customer-impacting mismatches, LangGraph manages investigation and approved recovery, and the customer receives a grounded status update.

Primary demo: a Razorpay **test** payment is captured, but merchant order creation is deliberately suppressed. The detector discovers the missing merchant order after a grace interval; AI investigates; policy-controlled mock recovery or escalation follows. The customer can ask about their order and receive a relevant response.

Two surfaces serve different audiences:

- **Public website:** explain the problem, product and demonstration clearly. Visitors should understand the value without knowing LangGraph or payment internals.
- **Operator workspace:** enable support teams to identify an incident, inspect evidence, review a recommendation, approve an allowed mock action and verify its outcome.

A third surface, the **customer demo**, illustrates checkout and support from a customer's perspective. Keep it separate from operator controls.

### UX principles

- White canvas, neutral borders, disciplined typography and generous but efficient spacing.
- Make the incident queue and evidence the visual focus; avoid giant decorative KPI cards.
- Show the difference between observed facts, AI suggestions, policy decisions, mock actions and verified outcomes.
- Support clear primary actions, not decorative buttons. Every visible action must navigate, perform an authorised operation, or explain why it is disabled.
- The application should feel like carefully designed B2B software, not an AI-generated template.

### Reference direction (visual inspiration, not a request to copy)

Use Linear's compact information hierarchy, Vercel's neutral surfaces and Stripe's precise data presentation as inspiration. Dribbble search terms: `minimal white enterprise SaaS dashboard`, `incident management dashboard light mode`, `developer API integration dashboard`, `minimal B2B SaaS landing page`, `workflow automation dashboard light`. No copied branding, illustrations, layouts or assets required.

---

## 2. Information architecture and navigation

Use routes supported by the existing router. The following names describe the intended structure. If there is already an equivalent URL, link to it and use a redirect/alias only if necessary.

| Proposed URL | Surface | Purpose | Access |
|---|---|---|---|
| `/` | Public landing | Explain product and open dashboard/demo | Public |
| `/dashboard` | Overview | Live incident counts, queue, recent activity | Operator/demo session |
| `/dashboard/incidents` | Incident list | Filter, search, prioritise incidents | Operator |
| `/dashboard/incidents/:id` | Incident detail | Evidence, investigation, approval, outcome | Authorised operator |
| `/dashboard/automations` | Automations | Explain enabled workflows and policy | Operator; editing only if implemented/authorised |
| `/dashboard/integrations` | Integrations | Razorpay test connection and event intake | Authorised operator |
| `/dashboard/settings` | Settings | Existing workspace/policy settings only | Admin as required |
| `/demo` | Customer demo | Test checkout, order status and customer support | Demo customer/session |
| `/dashboard/demo` | Demo controls (optional separate page) | Guarded test scenarios and reconciliation | Demo admin |

**Landing to dashboard:** Put an `Open dashboard` link in the header and a primary `Open dashboard` CTA in the hero. Both must navigate to `/dashboard` (or existing equivalent). Preserve any authentication checks. If the app currently has no authentication, use an explicitly local/controlled demo workspace rather than exposing sensitive data publicly. Never add a UI-only security bypass.

Sidebar navigation, in order: Overview, Incidents, Automations, Integrations. Add Settings only if it has real content. `Demo controls` belongs in a clearly labelled demo section when available. AI Investigation is the incident-detail experience, not a disconnected dashboard with invented output. Use contextual navigation into the incident detail investigation tab. A bottom `Back to website` link goes to `/`.

---

## 3. Design system — white-first, premium and understated

### 3.1 Colour palette

Use semantic CSS variables rather than arbitrary hex colours per component. Do not introduce a dark dashboard, purple AI gradients or a theme toggle for this MVP.

| Token | Value | Usage |
|---|---|---|
| `--background` | `#FFFFFF` | Main canvas, landing and dashboard |
| `--surface` | `#F8F9FA` | Sidebar, subtle sections, secondary background |
| `--foreground` | `#18181B` | Main text, headings |
| `--muted-foreground` | `#52525B` | Secondary readable text |
| `--subtle-text` | `#71717A` | Metadata and timestamps |
| `--border` | `#E4E4E7` | Cards, tables, dividers |
| `--control-border` | `#A1A1AA` | Inputs where a visible boundary is needed |
| `--accent` | `#2563EB` | Primary buttons, links, focus rings |
| `--accent-hover` | `#1D4ED8` | Primary hover |
| `--accent-soft` | `#EFF6FF` | Active navigation, selection |
| `--success` / `--success-soft` | `#166534` / `#F0FDF4` | Verified/resolved |
| `--warning` / `--warning-soft` | `#92400E` / `#FFFBEB` | Waiting/approval |
| `--danger` / `--danger-soft` | `#B91C1C` / `#FEF2F2` | Critical/error |
| `--info` / `--info-soft` | `#1D4ED8` / `#EFF6FF` | Investigation |

Use white primary surfaces with thin borders. Colour is functional; most of the page should remain neutral. Status chips use readable text and an optional small dot/icon. Never rely on colour alone. Validate text and control contrast in the finished UI.

### 3.2 Typography

Use **Geist** or **Inter** (pick one existing font; system sans-serif fallback). Use a monospace font for IDs, code samples and structured payload excerpts only. Avoid futuristic, oversized or ornamental fonts.

| Element | Size / line-height | Weight |
|---|---|---|
| Landing H1 | 52–56 / 58–64 px desktop; 34–40 mobile | 600–650 |
| Landing section heading | 30–36 / 38–44 px | 600 |
| Landing body | 16–18 / 26–28 px | 400 |
| Dashboard H1 | 26–28 / 34–36 px | 600 |
| Panel heading | 15–16 / 22 px | 600 |
| Dashboard body | 14 / 21 px | 400 |
| Table headings and labels | 12–13 / 18 px | 500–600 |
| Table data and navigation | 13–14 / 20 px | 400–500 |
| KPI number | 28–32 / 36 px | 600, tabular numbers |
| Metadata | 12–13 / 18 px | 400 |

Use normal sentence case. Limit negative letter spacing to large headings (about -0.02em). Do not put all labels in uppercase or make body text overly faint.

### 3.3 Layout, controls and interaction

- Spacing scale: 4, 8, 12, 16, 24, 32, 48, 64, 96 px. Use consistent gap utilities.
- Landing container: max-width 1200 px, gutters 32 desktop / 20 mobile. Sections: 64–96 px vertical spacing.
- Dashboard: sidebar 228–240 px, top header 60–64 px, main padding 24–32 px desktop, 16 mobile. Main content width can grow for tables; readable detail text should be constrained.
- Radius: 6 px small controls, 8 px buttons/cards, 10–12 px large panels. Avoid all-pill buttons and deeply rounded cards. Status chips may be compact pills.
- Borders: 1 px neutral. No visible shadow on routine dashboard cards; light elevation only for popovers/dialogs. Landing product preview may use a restrained shadow.
- Button heights: 36–40 px dashboard, 44–48 px landing CTAs. Input height 38–40 px. Icons 16–20 px. Ensure practical touch targets (44 px on touch layouts).
- Use one outline icon family, such as Lucide if already installed. No 3D AI brains, sparkle clusters, glowing robot avatars or emoji UI.
- Hover/focus transitions 120–180 ms; respect reduced motion. No looping animations, excessive motion, glassmorphism, gradients, decorative grids or enormous bento-card layouts.

### 3.4 Shared components

| Component | Where used | Behaviour |
|---|---|---|
| `Button` | All pages | Primary, secondary, ghost, danger; loading/disabled states; accessible focus |
| `Badge` / `StatusBadge` | Incident table/detail, integrations | Maps actual status/severity to colour + text |
| `Card` / `Panel` | Dashboard metrics, evidence, workflow | Thin border, compact header, optional actions |
| `DataTable` | Incidents, recent activity | Keyboard-accessible row links, filters, pagination if needed |
| `Tabs` | Incident details | Overview, Investigation, Timeline; preserve selected tab on data refresh |
| `EmptyState` | All data sections | Explain missing data and meaningful next action |
| `ErrorState` | Failed requests | Error summary and retry; no secret/error stack exposed |
| `Skeleton` | Loading sections | Match final layout; avoid fake data |
| `Dialog` | Mock approval, rejection, destructive changes | Shows action, impact, reason; submits once |
| `CopyField` | Integration and incident IDs | Copies safe IDs/endpoint examples; never secrets |
| `EnvironmentLabel` | Demo operator and checkout | Clearly identifies Test Mode or Simulation |
| `Toast` / inline feedback | Mutations | Server-confirmed feedback; accessible announcements |

---

## 4. Public landing page

### 4.1 Layout structure

```text
┌──────────────────────────────────────────────────────────────────┐
│ Product logo       Product   How it works   Integrations    Open dashboard │
├──────────────────────────────────────────────────────────────────┤
│ Proactive customer support             Product preview          │
│ Resolve customer issues before         White incident panel     │
│ they become support tickets.           Evidence → approval      │
│ Description                            → mock verification      │
│ [Open dashboard] [See how it works]                              │
├──────────────────────────────────────────────────────────────────┤
│ How it works — 01 Connect / 02 Detect / 03 Investigate / 04 Resolve│
├──────────────────────────────────────────────────────────────────┤
│ A concrete payment incident: captured payment, missing order    │
│ Customer support message       Operator investigation            │
├──────────────────────────────────────────────────────────────────┤
│ Integrations and safeguards — API, Razorpay Test, policy checks  │
├──────────────────────────────────────────────────────────────────┤
│ Explore the working demo.          [Open dashboard] [Try demo]   │
│ Footer — product name / demo status / links                      │
└──────────────────────────────────────────────────────────────────┘
```

This is a layout wireframe, not pixel-perfect art. Use real interface components rather than a giant hero illustration.

### 4.2 Section and component mapping

| Section / component | Layout and copy | Link / data connection |
|---|---|---|
| `MarketingHeader` | White background, 68 px height, logo left, compact nav, restrained blue CTA | Logo `/`; Product `#product`; How it works `#how-it-works`; Integrations `#integrations`; dashboard link `/dashboard` |
| `Hero` | 2-column layout desktop, single column mobile. Small eyebrow `Proactive customer support`; H1 `Resolve customer issues before they become support tickets.` | Primary CTA `Open dashboard` → dashboard; secondary `See how it works` → section anchor |
| `HeroDescription` | `Connect payment and application events, investigate customer-impacting issues, and coordinate policy-controlled resolutions from one workspace.` | Static honest product description; no fake customer proof |
| `ProductPreview` | White incident detail preview, thin border, compact timeline, evidence and proposed action | Read-only component using labelled sample data or sanitised fixture; `Illustrative demo` visible. Do not fetch private incident data on landing |
| `HowItWorks` | Four horizontal numbered steps; stack mobile | Connect events → Detect failed outcomes → Investigate evidence → Resolve or escalate. Static explanation of actual workflow, not animated decoration |
| `PaymentUseCase` | Two-column scenario with short event timeline and customer status | Example: ₹500 test payment captured, order missing, incident created; mock recovery after approval. CTA `Try the demo` → `/demo` |
| `IntegrationsSection` | Small icon/text blocks: Event API, Razorpay Test Mode, LangGraph workflow, model API | Describe current support accurately. Use `Planned` for SDK or unavailable integrations; do not show false Connected badges |
| `SafeguardsSection` | Short list: selective data, policy-controlled actions, human review | Link to applicable integration/automation page only if route/access exists. Do not claim certifications or production-grade compliance |
| `FinalCTA` | Neutral full-width section, heading `Explore the working demo` | Primary `/dashboard`, secondary `/demo` |
| `MarketingFooter` | Brand, internal links and `Hackathon prototype · Test mode` | Existing documentation links only; omit dead Privacy/Terms links if none exist |

**Landing copy rules:** No fake testimonials, trusted-by logo strips, fake awards, 99.9% uptime, percentage savings, fake sign-up counts or unsupported claims of autonomous production refunds. Prefer concise direct text. No unnecessary pricing/blog pages for the MVP.

---

## 5. Dashboard workspace — all white, operational not decorative

### 5.1 Shell and overview layout

```text
┌──────────────┬───────────────────────────────────────────────────┐
│ Product      │ Workspace / Overview           Test mode   Demo  │
│ Workspace    ├───────────────────────────────────────────────────┤
│              │ Overview                          [Open demo]    │
│ Overview     │ Monitor customer-impacting incidents.            │
│ Incidents    │                                                   │
│ Automations  │ [Open] [Needs review] [Resolved] [Escalated]       │
│ Integrations │                                                   │
│              │ Incident queue                     [View all]     │
│ Demo controls│ Search             Status     Severity            │
│              │ ID | Issue | Severity | Status | Updated | >      │
│              │ ...                                               │
│              │                                                   │
│              │ Recent activity        Integration / workflow     │
│ Back to site │ Actual backend events  Actual health or unknown   │
└──────────────┴───────────────────────────────────────────────────┘
```

Sidebar uses white or `#F8F9FA`, with a 1 px right border. Active item has a soft blue/neutral highlight, not an oversized solid button. Topbar has breadcrumb and environment indicator; include account menu only if existing functionality exists. Do not add a fake global search or notification bell.

### 5.2 Component-to-data mapping

| Component | Specific area | Input / connection | Interaction |
|---|---|---|---|
| `DashboardShell` | Persistent layout | Router, existing session/tenant context | Renders nested routes, protects workspace |
| `SidebarNav` | Left rail | Route config and authorised features | Navigates real routes; active item follows URL |
| `WorkspaceHeader` | Topbar | Current route/session + known environment | Breadcrumb, back navigation; test label derived from config |
| `OverviewHeader` | Main title | No remote data | `Open demo` → `/demo` |
| `IncidentMetrics` | Compact 4-cell row | Incident summary endpoint or full accessible incident collection | Click metric → filtered incidents page; scope labels explicit |
| `IncidentQueue` | Main table | `GET /api/incidents` or existing equivalent | Search/filter, row link opens detail |
| `RecentActivity` | Lower panel | Actual audit/events feed if supported | Link to related incident. Hide if not available or explain unavailability |
| `IntegrationHealth` | Lower panel | Actual backend connection/last verified event | Link to integrations; unknown if health not measured |

Metric definitions: **Open** = active confirmed incidents (including review/escalated if active); **Needs review** = awaiting_approval; **Resolved** = resolved; **Escalated** = escalated or human_handling. Label counts as overlapping where applicable. Exclude unconfirmed candidates from the open count. Use a clear time scope such as `All recorded incidents` or `Last 24 hours` based on actual data. Do not calculate global totals from a paginated subset; if backend only returns a page, use a summary endpoint or explicitly label the subset. Do not add synthetic trends or percentage changes.

Table columns: Incident ID, issue/title, severity, status, last updated, chevron. Optional source column on wide screens. Use 48–52 px rows. Default newest updated first; allow actual sorting if available. Filters: status, severity, search by safe incident or checkout reference. Keep raw payment identifiers in details or masked where appropriate.

---

## 6. Incidents and AI Investigation

### 6.1 Incidents list

The full incident list reuses `IncidentQueue`/`DataTable`, with filter toolbar and count. URL query parameters can preserve search/filter state (e.g., `?status=awaiting_approval`). Use server pagination/search if supported; otherwise operate on a complete small demo dataset. Distinguish no incidents from no matching filters and failed network requests.

### 6.2 Incident detail — principal demo screen

```text
Incidents / INC-104                                  [Back to incidents]
Captured payment; merchant order missing        [High] [Needs review]
Detected at ...  ·  Checkout ...  ·  Test mode

[Overview] [Investigation] [Timeline]
┌────────────────────────────────────────┬──────────────────────────────┐
│ Verified evidence                      │ Proposed resolution          │
│ Payment: Captured (test)               │ Recreate merchant order     │
│ Merchant order: Missing                │ AI recommendation           │
│ Sources: provider / merchant DB        │ Policy: human approval      │
│                                        │ [Review mock recovery]      │
│ Investigation summary                  │ [Reject / escalate]         │
│ Concise diagnosis + evidence refs      │                              │
│                                        │ Customer update              │
│ Event timeline / workflow steps        │ Safe status message          │
│ Capture → mismatch → investigation     │ Prevention suggestion        │
└────────────────────────────────────────┴──────────────────────────────┘
```

| Component | Location | Backend data | Behaviour |
|---|---|---|---|
| `IncidentHeader` | Above tabs | `id`, `type`, `severity`, `status`, timestamps | Breadcrumb and readable issue title |
| `EvidencePanel` | Overview left | `evidence`, payment verification, merchant state | Explicit source and timestamp; unknown is not failed |
| `InvestigationPanel` | Investigation tab / overview excerpt | `agent_summary`, structured diagnosis, evidence references | Label AI output `AI recommendation`; no fake chain-of-thought; show concise rationale |
| `WorkflowRun` | Investigation tab | Persisted graph node/run state if available | Show actual completed/current/waiting stages; if unavailable use event timeline, not pretend live nodes |
| `ActionReviewPanel` | Right column | `proposed_action`, policy/approval state, action ledger | Approve only when backend permits; review dialog; reject/escalate via actual supported operation |
| `CustomerUpdatePanel` | Right column | Safe `customer_message` or current support status | Preview/copy only unless actual messaging exists; no claim of delivery |
| `PreventionTipPanel` | Right column lower | `developer_prevention_tip` | Clearly advisory, optional; not applied code changes |
| `IncidentTimeline` | Timeline tab | Verified event, incident and action audit history | Chronological timestamps and actor/source labels |
| `OutcomePanel` | Action area after execution | Action result + verification status | Shows `Mock recovery verified` only on confirmed local outcome |

Use a 2:1 grid on large desktop; stack right-side actions below evidence or use an accessible sticky action area on small screens. Render source details with safe structured fields, not raw arbitrary HTML or full payment logs. Timeline entries distinguish System, AI and Human. Use actual timestamps formatted consistently in the viewer's timezone with exact time available.

### 6.3 Status mapping

Map current backend enums; these are proposed labels from the existing integration spec. Do not manufacture states in the frontend.

| Backend status | UI label | Treatment |
|---|---|---|
| `candidate`, `verifying` | Verifying | Neutral/blue, no action |
| `open` | Open | Neutral |
| `investigating` | Investigating | Blue |
| `awaiting_approval` | Needs review | Amber |
| `executing_mock_action` | Running mock action | Blue |
| `verifying_outcome` | Verifying outcome | Blue |
| `resolved` | Resolved | Green |
| `escalated`, `human_handling` | Escalated / Human review | Amber |
| `no_issue`, `closed` | No issue / Closed | Neutral |

Severity is independent of status. High/critical does not imply payment verified. If the server returns an unknown status, display a neutral readable fallback and disable unsafe actions rather than guessing.

### 6.4 Approval and resolution behaviour

1. Operator opens the mock recovery review dialog. Display proposed action, evidence summary, current policy requirement and explicit `Simulation — no real money moved` copy.
2. Approval submits to the existing authorised backend endpoint. Include existing action ID/version if supported. Disable repeat clicks while pending; server-side idempotency remains mandatory.
3. Backend revalidates current payment/order state and policy, executes allowed mock action, records outcome, or rejects stale/ineligible action.
4. Refetch incident and related list/metrics. Show confirmation only after the server returns success; a successful request is not necessarily a verified resolution.
5. If stale, display a concise explanation and refresh. If execution fails or is unverified, show actual status and follow-up route. Never update to Resolved optimistically.

---
## 7. Automations and integrations

### Automations page

Use a compact list or table of actual workflows, with name, trigger, approval policy and configured state. For the MVP, focus on `Captured payment without merchant order`. Selecting it opens a detail panel with the trigger, grace period, read-only investigation tools, policy gates and mock actions.

Represent the workflow as a simple vertical step list or restrained horizontal flow:

```text
Receive event → Verify evidence → Detect mismatch → AI investigation
                                                   ↓
                                      Validate policy → Review if required
                                                   ↓
                                      Mock recovery → Verify outcome
```

- `WorkflowList` reads actual workflow configuration; if hardcoded, label `MVP workflow` and keep it read-only.
- `WorkflowDetail` displays configured thresholds and allowed actions; never present invented edit/save controls.
- `PolicySummary` shows backend-enforced approvals and test-only restrictions. Do not treat a UI setting as authority to execute financial actions.
- `RunHistory` links to existing incident runs if recorded; otherwise omit it.
- If AI-generated workflow suggestions already exist, show them as drafts requiring validation and admin approval. A full drag-and-drop workflow builder is not required.

### Integrations page

| Component | Connection | UI behaviour |
|---|---|---|
| `IntegrationCard` | Real configured provider metadata | Razorpay Test Mode, event API, model provider where available; show Configured, Not configured, or Unknown |
| `EndpointExample` | Existing API base URL and event route | Safe sample request; copy button; placeholders, not real credentials |
| `WebhookStatus` | Recorded verified webhook/event ledger | Last verified event and optional duplicate count if available |
| `ModelProviderStatus` | Backend configuration/health if implemented | Show provider name and actual readiness; no API key display |
| `SdkInfo` | Static roadmap text | SDK planned; explain current REST/webhook integration |

If a real key management feature already exists, reuse its server-side security controls and mask keys. Otherwise show documentation only. Do not implement fake Connect buttons or store secret keys in frontend code, localStorage or public environment variables. Razorpay secret, webhook signing secret and model API keys are server-only. The Razorpay public test key ID may be sent through the existing checkout contract.

---

## 8. Customer demo and support interface

This page demonstrates SA02's required customer-query capability in addition to proactive monitoring. It is visually consistent with the white SaaS theme, but appears as a separate minimal merchant storefront, not an operator screen.

| Component | Area | Connection and behaviour |
|---|---|---|
| `DemoProduct` | Left panel | Existing product/fixture; display backend price, e.g. ₹500 |
| `CheckoutButton` | Product action | Create checkout on backend; use Razorpay Test Checkout or labelled simulation |
| `CheckoutStatus` | Right panel | Actual verified payment and merchant order status; distinguish pending, failed and confirmed |
| `SupportChat` | Right panel or below checkout | Send customer question to authorised support endpoint scoped to the active checkout |
| `EscalationStatus` | Chat/status area | Display actual case status or offer supported escalation; do not fabricate a ticket number |
| `DemoModeBanner` | Top of demo | Persistent `Test mode — no real funds transferred` label |
| `DemoScenarioControl` | Protected operator-only route | Select Normal, Skip order creation, Delay, etc. through existing demo admin endpoint |

Suggested support question: `My payment went through, but where is my order?` A customer sees a grounded status response and next steps, not operator diagnostics, internal stack traces or unrelated customer records.

Keep fault controls out of the public customer view. The guarded demo admin may switch a test scenario and optionally trigger reconciliation. The backend must prevent production activation. The dashboard must not create mock incidents solely because a UI toggle changed; incidents must arise from the actual detector and evidence flow.

---

## 9. Frontend/backend connection contract

Use the routes below as mappings from the earlier Razorpay/LangGraph spec. They are proposed, not confirmed deployed interfaces. Inspect existing API documentation and code, then create a single typed API adapter around the real endpoints.

| Frontend operation | Existing/proposed backend route | Expected effect |
|---|---|---|
| Load dashboard / incidents | `GET /api/incidents` | Accessible incident records; summary if supported |
| Open incident | `GET /api/incidents/{id}` | Evidence, agent proposal, history and allowed actions |
| Approve mock action | `POST /api/incidents/{id}/approve` | Revalidate, execute or queue permitted mock action |
| Reject proposal / escalate | `POST /api/incidents/{id}/reject` | Reject and escalate as supported |
| Initiate test checkout | `POST /api/demo/checkout` | Local checkout intent + Razorpay test order |
| Verify checkout response | `POST /api/payments/verify-checkout` | Server signature verification and reconciliation |
| Send customer query | `POST /api/support/query` | Customer-scoped grounded response |
| Configure test fault | `POST /api/demo/fault-mode` | Protected test-only scenario |
| Trigger demo reconciliation | `POST /api/demo/reconcile` | Optional protected demo action |
| Receive Razorpay events | `POST /api/webhooks/razorpay` | Provider → backend only, signed webhook |
| Receive merchant events | `POST /api/internal/events` | Authenticated server → backend only |

The final two routes are NOT browser actions; show their documentation on the integrations page. Do not call an internal-key endpoint from a public browser. Reuse same-origin proxy/configuration where existing; handle CORS at the server, not by disabling security.

### Data flow and state ownership

```text
Customer checkout ──► Merchant backend ──► Razorpay Test Mode
                              │                 │ verified events
                              └───────► Event ledger ◄──────────┘
                                           │
                            Detector + LangGraph + policy checks
                                           │
                                    Incident / audit DB
                                           │
                                     FastAPI read/write API
                                           │
                            Frontend typed API adapter / cache
                               │          │             │
                          Overview    Incidents    Customer support
```

- Server owns all incident status, workflow decisions, integration status, evidence, permissions and execution outcomes.
- Frontend owns filters, tabs, modal visibility, local form state and display preferences.
- Reuse existing state/fetch library; avoid introducing a second global store. If no cache library is installed, a small fetch wrapper and hooks are enough.
- Define types from actual server schemas. Use a normalisation layer for UI display labels only. Do not use arbitrary `any` across components.
- Poll incident list/detail every 3–5 seconds during the demo if no existing real-time mechanism exists; stop polling when hidden/unmounted and back off on error. Refetch immediately after approved mutations. Reuse SSE/WebSocket only if already implemented or clearly necessary. This is a proposed demo refresh interval, not a real-time guarantee.
- Handle network loss, 401/403, missing incident, stale action, 429 and server error without crashing. Preserve last successful data with a stale indicator where appropriate.
- Format currency from integer paise; use the correct currency and locale. Distinguish zero from unknown/null. Format timestamp consistently; include timezone in detailed audit views.

### Illustrative frontend type (adapt to actual contract)

```ts
type IncidentView = {
  id: string;
  type: string;
  severity: string;
  status: string;
  firstDetectedAt: string;
  updatedAt: string;
  checkoutRef?: string;
  evidence?: Array<{
    label: string;
    value: string;
    source: string;
    verifiedAt?: string;
  }>;
  agentSummary?: string;
  proposedAction?: { id?: string; label: string; requiresApproval: boolean };
  allowedActions?: string[];
};
```

This is a UI view model, not a requirement to change the database or server field names. Use real server permissions and action versioning when available; `allowedActions` is not an authorisation boundary in the browser.

---

## 10. Suggested component organisation

Adapt to current repository conventions (illustrative React-style tree):

```text
src/
  routes/ or app/                  # Existing routing convention
    landing
    dashboard/
      overview
      incidents/
        index
        detail
      automations
      integrations
      demo-controls                # only if protected and implemented
    demo
  components/
    ui/                            # Existing primitives; reuse first
    marketing/
      MarketingHeader
      Hero
      ProductPreview
      HowItWorks
      PaymentUseCase
      IntegrationsSection
      FinalCTA
      MarketingFooter
    dashboard/
      DashboardShell
      SidebarNav
      WorkspaceHeader
      IncidentMetrics
      IncidentQueue
      RecentActivity
      IntegrationHealth
    incidents/
      IncidentHeader
      EvidencePanel
      InvestigationPanel
      WorkflowRun
      ActionReviewPanel
      IncidentTimeline
      CustomerUpdatePanel
      OutcomePanel
    automations/
      WorkflowList
      WorkflowDetail
      PolicySummary
    integrations/
      IntegrationCard
      EndpointExample
      WebhookStatus
    demo/
      DemoProduct
      CheckoutButton
      CheckoutStatus
      SupportChat
  lib/
    api/                           # Existing API adapter + typed contracts
    incident-display.ts            # Status labels and severity mapping
  styles/                          # Global light theme and tokens
```

Do not split every small label into a separate component. Extract components where reused or where clear feature boundaries improve maintainability. Avoid duplicate dashboard layouts and repeated inline styles.

---

## 11. Responsive layout and accessibility

| Width | Landing | Dashboard |
|---|---|---|
| ≥ 1200 px | Two-column hero; constrained max-width | Persistent sidebar, 4 KPI cells, 2-column detail |
| 768–1199 px | Reduced heading size; preview fits width | Collapsible sidebar, 2×2 KPI cells; compact table |
| < 768 px | Single-column hero, compact header/nav | Drawer navigation, stacked panels, readable list/table with local horizontal scroll if necessary |

- No page-wide horizontal scrolling at 360 px. Preserve access to the most important table columns (issue, status, severity).
- All links/buttons keyboard reachable; clear visible focus; proper labels and semantic landmarks (`header`, `nav`, `main`, `footer`).
- Dialogs trap focus and restore it on close. Use accessible table headings and meaningful link names.
- Announce important asynchronous status changes through appropriate live regions, not repeated noisy announcements during polling.
- Use WCAG AA contrast as a target; check text, badges and control boundaries. Respect reduced-motion settings.
- Keep hero preview lightweight; use CSS and real components rather than large stock images or video. Avoid layout shift from font loading and skeleton replacement.

---

## 12. Implementation sequence (prioritise working demo)

### Phase 1 — Foundation and landing

- Audit code, establish theme variables and shared primitives without replacing working UI logic.
- Build public landing route, header, hero preview, how-it-works, use case, integrations, final CTA and footer.
- Connect all landing dashboard CTAs to the actual operator route; customer demo CTA to actual checkout/demo route.
- Add dashboard shell and navigation. Confirm direct navigation and refresh work for nested routes.

### Phase 2 — Connected dashboard and incident details (highest priority)

- Connect incident list, summary metrics and filters to backend; reuse existing client.
- Build incident detail with evidence, recommendation, timeline and review action.
- Connect approval/rejection, loading/error handling and refresh. Verify mock outcome is server-derived.

### Phase 3 — Customer and automation journey

- Preserve and polish existing checkout; integrate customer query flow and status display.
- Implement read-only workflow and integration panels using actual configuration.
- Expose demo controls only where supported and protected. Confirm test mode labelling throughout.

### Phase 4 — Visual polish and validation

- Remove decorative AI visual clichés, inconsistent radii, excessive shadows and duplicate fonts.
- Review landing and dashboard at 1440, 1024 and 390 px widths, keyboard navigation and empty/error states.
- Run build, tests and end-to-end demo. Document actual limitations; do not block the MVP on optional charts or an advanced workflow editor.

---

## 13. Acceptance checklist and demo walkthrough

- [ ] Public landing loads with premium minimal white visual system.
- [ ] Header and hero `Open dashboard` links reach real dashboard; `Try demo` reaches real demo.
- [ ] Dashboard remains white and uses consistent typography, spacing, borders and compact controls.
- [ ] Sidebar links reach implemented pages; unsupported features are clearly read-only or absent.
- [ ] Incident table and counts reflect accessible real backend records, with working filters and empty/error states.
- [ ] A normal test checkout does not create a missing-order incident.
- [ ] A captured test payment with suppressed merchant order creates an incident after the configured grace period.
- [ ] Incident detail shows verified evidence and an explicitly labelled AI recommendation.
- [ ] Mock action requires configured approval; repeated or stale actions are safely rejected by backend.
- [ ] Outcome appears only after backend confirmation; no actual refund is claimed.
- [ ] Customer query retrieves only the authorised checkout's safe status and supports escalation.
- [ ] Duplicate events do not create duplicate incident/action rows.
- [ ] No model API keys, payment secrets, sensitive raw logs or other customer data exposed.
- [ ] Landing preview and fault injection are clearly marked as illustrative/test where applicable.
- [ ] Mobile navigation and incident detail work; keyboard/focus states usable; build and relevant tests pass.

### Judge demo

1. Open the landing page and explain the product in one sentence.
2. Click `Open dashboard`; show the actual incident queue and approved workflow configuration.
3. Set the protected demo scenario to skip merchant order confirmation.
4. Open customer demo and complete a Razorpay Test Mode payment (or clearly labelled mock fallback).
5. Show payment confirmed but merchant order pending. Wait for the detector's configured grace period.
6. Open the new incident from the dashboard; inspect evidence, agent recommendation and policy requirements.
7. Approve the permitted mock recovery, show verification and updated status.
8. Ask the customer chatbot about the order; show the grounded status update. If unresolved, demonstrate escalation instead.

Do not claim that fault injection is a real Razorpay defect or that mock actions transfer money. Do not invent success metrics. If an LLM, webhook or payment provider is unavailable, show the real fallback state and label simulated data honestly.

---

## 14. Final instruction to Claude

> Inspect the current SA02 MVP and implement this white, premium minimalist SaaS design incrementally. Preserve all working backend logic and existing payment/agent integrations. Build a polished public landing page with real dashboard navigation, then a compact operator workspace with actual incident data, evidence, policy-controlled action review, and customer support integration. Reuse the current stack and APIs; adapt proposed route/component names to the actual repository. Do not create fake metrics, fake integrations, decorative AI effects, or a disconnected static dashboard. Keep Test Mode and mock recovery visibly labelled. Prioritise an end-to-end working silent-failure demo over extra features. Verify build, routing, data, security and responsive states, then provide a short implementation report identifying what is connected, simulated, and still missing.
