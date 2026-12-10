const app = document.querySelector('#app');
const path = location.pathname.replace(/\/$/, '') || '/';
const params = new URLSearchParams(location.search);
const escapeMap = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const esc = value => String(value ?? '').replace(/[&<>"']/g, char => escapeMap[char]);
const pretty = value => String(value ?? '').toLowerCase().replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
const links = [
  ['/dashboard', 'Overview'], ['/dashboard/incidents', 'Incidents'],
  ['/dashboard/analytics', 'Analytics'], ['/dashboard/automations', 'Automations'], ['/dashboard/integrations', 'Integrations'],
];
const labels = {
  detected: ['Investigating', 'info'], verification_pending: ['Verification pending', 'warning'],
  awaiting_approval: ['Needs review', 'warning'], escalated: ['Escalated', 'warning'],
  action_executed: ['Verifying outcome', 'info'], resolved: ['Resolved', 'success'], dismissed: ['Dismissed', ''],
  high: ['High', 'danger'], critical: ['Critical', 'danger'], medium: ['Medium', 'warning'], low: ['Low', ''],
};
const titles = {
  ORDER_NOT_CREATED_AFTER_PAYMENT: 'Payment confirmed, merchant order missing',
  DUPLICATE_PAYMENT: 'Duplicate payment', CUSTOMER_REPORTED: 'Customer-reported issue',
};
const brand = '<a class="brand" href="/"><span class="brand-mark" aria-hidden="true">Q</span> Qubix</a>';
const money = (paise, currency) => new Intl.NumberFormat('en-IN', {style: 'currency', currency}).format(paise / 100);
const chip = (text, style = '') => `<span class="chip ${style}">${esc(text)}</span>`;
const badge = value => chip(...(labels[value] || [pretty(value) || 'Unknown', '']));
const title = incident => titles[incident.type] || pretty(incident.type);
const incidentUrl = id => '/dashboard/incidents/' + encodeURIComponent(id);
const when = value => {
  if (!value) return 'Unknown';
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return 'Unknown';
  const display = new Intl.DateTimeFormat(undefined, {
    month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short',
  }).format(date);
  return `<time datetime="${esc(date.toISOString())}" title="${esc(date.toLocaleString())}">${esc(display)}</time>`;
};
const facts = rows => `<dl class="facts">${rows.map(([label, value]) =>
  `<div><dt>${esc(label)}</dt><dd>${value}</dd></div>`).join('')}</dl>`;
const skeleton = '<div class="panel skeleton" role="status" aria-label="Loading"></div>';
const head = (titleText, description, action = '') => `<div class="page-head"><div><h1>${esc(titleText)}</h1>
  ${description ? `<p class="muted">${esc(description)}</p>` : ''}</div>${action}</div>`;
// Hosted mode: the page is served by Firebase Hosting and talks to a Qubix server running elsewhere
// (usually a laptop exposed through a tunnel). Locally, the page and the server share one origin.
const store = {
  get: (area, key) => { try { return window[area].getItem(key); } catch { return null; } },
  set: (area, key, value) => { try { value == null ? window[area].removeItem(key) : window[area].setItem(key, value); } catch {} },
};
const hosted = !['127.0.0.1', 'localhost'].includes(location.hostname)
  && !document.querySelector('meta[name="qubix-api"][content="same-origin"]');
function serverOrigin(value) {
  try {
    const url = new URL(value);
    const local = ['127.0.0.1', 'localhost'].includes(url.hostname);
    if (url.protocol === 'https:' || (url.protocol === 'http:' && local)) return url.origin;
  } catch {}
  return null;
}
if (hosted && params.get('server')) {
  const origin = serverOrigin(params.get('server'));
  if (origin && origin !== store.get('localStorage', 'qubix_server')) {
    store.set('localStorage', 'qubix_server', origin);
    store.set('sessionStorage', 'qubix_session', null);
    store.set('localStorage', 'qubix_checkout', null);
  }
  history.replaceState(null, '', location.pathname);
}
const apiBase = hosted ? store.get('localStorage', 'qubix_server') : '';
let currentSession = {};
let currentIncident;
let checkoutId;
let pollTimer;
let lastRender;
let failures = 0;
let workspaceRequest = 0;

async function api(route, {method = 'GET', body, download = false} = {}) {
  if (hosted && !apiBase) throw Object.assign(new Error('No Qubix server is connected.'), {status: 0});
  const headers = body ? {'Content-Type': 'application/json'} : {};
  if (hosted) {
    const session = store.get('sessionStorage', 'qubix_session');
    const checkout = store.get('localStorage', 'qubix_checkout');
    if (session) headers['X-Qubix-Session'] = session;
    if (checkout) headers['X-Qubix-Checkout'] = checkout;
  }
  let result;
  try {
    result = await fetch(apiBase + '/saas-api' + route, {
      method, cache: 'no-store', signal: AbortSignal.timeout(12000), headers,
      ...(body ? {body: JSON.stringify(body)} : {}),
    });
  } catch (error) {
    if (!hosted) throw error;
    throw new Error(`Cannot reach the Qubix server at ${apiBase}. Is start-qubix-public.bat still running on the host laptop?`);
  }
  if (download && result.ok) return result.blob();
  let data;
  try { data = await result.json(); } catch { data = {}; }
  if (!result.ok) {
    const error = new Error(typeof data.detail === 'string' ? data.detail : `Request failed (${result.status}).`);
    error.status = result.status;
    throw error;
  }
  return data;
}

function notice(node, message, severity = '') {
  node.className = `notice ${severity}`;
  node.textContent = message;
}

function nav() {
  const routes = [...links];
  if (currentSession.demoAdmin) routes.push(['/dashboard/demo', 'Demo controls']);
  return routes.map(([url, name]) => {
    const active = path === url || (url.endsWith('/incidents') && path.startsWith(url + '/'));
    return `<a href="${url}"${active ? ' aria-current="page"' : ''}>${name}</a>`;
  }).join('');
}

function workspaceShell() {
  app.innerHTML = `<div class="workspace">
    <aside class="sidebar">${brand}<nav class="nav" aria-label="Workspace">${nav()}</nav>
      <a class="button ghost workspace-home" href="/">Back to website</a></aside>
    <div class="workspace-body">
      <header class="topbar"><details class="mobile-nav"><summary>Workspace menu</summary>
        <nav class="nav panel" aria-label="Mobile workspace">${nav()}<a href="/">Back to website</a></nav>
      </details><span class="meta">Support workspace</span>
      <div class="button-row">${chip('Simulation', 'info')}<a class="button ghost" href="/demo">Customer demo</a>
      ${currentSession.signedIn ? '<button class="button ghost" data-do="logout">Sign out</button>' : ''}</div></header>
      <main id="main"><div class="workspace-feedback"><p id="feedback" class="notice" role="status"></p></div>
        <section id="view">${skeleton}</section></main>
    </div></div>
    <dialog id="review" aria-labelledby="review-title"><form id="review-form">
      <h2 id="review-title"></h2><div id="review-body"></div><p class="notice" id="review-feedback" role="status"></p>
      <div class="button-row"><button type="button" class="button" data-do="cancel-review">Cancel</button>
        <button class="button primary" type="submit" id="confirm-review"></button></div>
    </form></dialog>`;
}

function login() {
  document.querySelector('#view').innerHTML = `${head('Operator workspace', 'Sign in to view incidents and review mock actions.')}
    <div class="panel inset login"><h2>Sign in</h2>
      <form id="login" class="stack"><label>Operator key<input type="password" name="key" autocomplete="current-password" required></label>
      <div><button class="button primary">Sign in</button></div><p class="notice" role="status"></p></form>
    </div>`;
}

function metrics(data) {
  const states = [
    ['Open', 'open', 'group=open'], ['Needs review', 'needs_review', 'state=awaiting_approval'],
    ['Resolved', 'resolved', 'state=resolved'], ['Escalated', 'escalated', 'state=escalated'],
  ];
  return `<section aria-label="Incident counts"><p class="meta">All recorded incidents · Counts can overlap</p>
    <div class="metrics panel">${states.map(([label, key, query]) =>
    `<a href="/dashboard/incidents?${query}"><span class="muted">${label}</span><strong>${esc(data[key])}</strong></a>`).join('')}</div></section>`;
}

function queue(rows, filtered = false, withFilters = false) {
  const option = (value, current, label) =>
    `<option value="${esc(value)}"${value === current ? ' selected' : ''}>${esc(label || pretty(value))}</option>`;
  const state = params.get('state') || '';
  const severity = params.get('severity') || '';
  const filterForm = withFilters ? `<form class="filters" action="/dashboard/incidents">
    <label>Search<input name="q" value="${esc(params.get('q'))}" placeholder="Incident or checkout ID"></label>
    <label>Status<select name="state">${option('', state, 'All statuses')}${Object.entries(labels).slice(0, 7)
      .map(([s, [label]]) => option(s, state, label)).join('')}</select></label>
    <label>Severity<select name="severity">${option('', severity, 'All severities')}${['high', 'medium', 'low', 'critical']
      .map(s => option(s, severity)).join('')}</select></label>
    ${params.get('group') === 'open' ? '<input type="hidden" name="group" value="open">' : ''}
    <button class="button">Apply</button><a class="button ghost" href="/dashboard/incidents">Clear</a></form>` : '';
  return `<section class="panel"><div class="panel-head"><div><h2>${withFilters ? 'Incident queue' : 'Recent incidents'}</h2>
    <p class="meta">${rows.length} ${rows.length === 1 ? 'incident' : 'incidents'}${params.get('group') === 'open' ? ' · Open' : ''}</p></div>
    ${withFilters ? '' : '<a href="/dashboard/incidents">View all</a>'}</div>${filterForm}
    ${rows.length ? `<div class="table-scroll"><table><thead><tr><th scope="col">Issue</th><th scope="col">Severity</th>
      <th scope="col">Status</th><th scope="col" class="table-optional">Updated</th></tr></thead><tbody>${rows.map(row =>
      `<tr><td><a href="${incidentUrl(row.id)}">${esc(title(row))}</a><div class="meta mono">${esc(row.id)}</div></td>
      <td>${badge(row.severity)}</td><td>${badge(row.state)}</td><td class="table-optional">${when(row.updated_at)}</td></tr>`).join('')}</tbody></table></div>` :
      `<p class="empty">${filtered ? 'No incidents match these filters.' : 'No incidents recorded yet.'}</p>`}</section>`;
}

function health(integrations) {
  const provider = integrations.payment_provider;
  return facts([['Payment adapter', chip(provider.reachable ? 'Simulation available' : 'Unavailable', provider.reachable ? 'info' : 'warning')],
    ['Razorpay Test Mode', chip(provider.razorpay_configured ? 'Configured' : 'Not configured')],
    ['Last merchant event received', when(integrations.event_api.last_received_at)]]);
}

function activity(data) {
  return `<section class="panel"><div class="panel-head"><h2>Recent activity</h2></div>
    ${data.length ? `<ul class="activity">${data.map(row => `<li><div><strong>${esc(stepLabel(row.step))}</strong>
    <div><a class="mono" href="${incidentUrl(row.incident_id)}">${esc(row.incident_id)}</a></div></div>
    <span class="meta">${when(row.ts)}</span></li>`).join('')}</ul>` : '<p class="empty">No activity recorded yet.</p>'}</section>`;
}

function stepLabel(step) {
  if (step.startsWith('state:')) {
    const to = step.split('->')[1];
    return labels[to]?.[0] || pretty(to);
  }
  return pretty(step);
}

function evidence(data) {
  const record = data.evidence || {};
  return `<section class="panel inset"><h2>Evidence</h2>${facts([
    ['Payment state', record.provider_verified_status ? `${esc(pretty(record.provider_verified_status))} · Mock provider verified` :
      record.payment_event_status ? `${esc(pretty(record.payment_event_status))} · Merchant event` : 'Unknown'],
    ['Merchant order at detection', typeof record.order_found === 'boolean' ? (record.order_found ? 'Found · Merchant records' : 'Missing · Merchant records') : 'Unknown'],
    ['Payment event time', when(record.payment_confirmed_at)], ['Detector checked', when(record.checked_at)],
    ['Checkout or payment reference', `<span class="mono">${esc(data.transaction_ref || 'Unknown')}</span>`],
  ])}</section>`;
}

function investigation(data) {
  const analysis = data.analysis;
  return `<section class="panel inset"><div class="button-row"><h2>Investigation</h2>
    ${analysis ? chip(analysis.engine === 'llm' ? 'AI recommendation' : 'Rules-based assessment', 'info') : ''}</div>
    <p class="muted">${esc(analysis?.explanation || 'An investigation has not been recorded.')}</p>
    ${analysis?.recommended_action ? facts([['Recommendation', esc(pretty(analysis.recommended_action))]]) : ''}
    ${analysis?.developer_prevention_tip ? `<h3>Prevention suggestion</h3><p>${esc(analysis.developer_prevention_tip)}</p>` : ''}</section>`;
}

function timeline(data) {
  const entries = data.audit_log || [];
  return `<section class="panel inset"><h2>Incident timeline</h2>
    ${entries.length ? `<ul class="timeline">${entries.map(row => {
      const actor = row.actor.startsWith('agent:llm') ? 'AI' : row.actor.startsWith('customer:') ? 'Customer'
        : row.actor.startsWith('agent:rules') ? 'Rules engine'
        : ['detector', 'verifier', 'policy_engine', 'ingest'].includes(row.actor.split(':')[0]) ? 'System' : 'Operator';
      return `<li><div><strong>${esc(stepLabel(row.step))}</strong><div class="meta">${actor} · ${esc(pretty(row.actor.split(':')[0]))}</div></div>
      <span class="meta">${when(row.ts)}</span></li>`;
    }).join('')}</ul>` : '<p class="muted">No timeline entries are available.</p>'}</section>`;
}

function recovery(data) {
  const action = data.policy_decision?.action;
  const available = data.allowed_operations || [];
  const resolved = data.state === 'resolved' && data.outcome?.mocked && data.outcome?.result === 'refund_settled';
  const recordedOutcome = data.outcome?.result;
  return `<aside class="stack">
    <section class="panel inset"><h2>Proposed resolution</h2>
      ${facts([['Policy action', esc(action ? pretty(action) : 'No action recorded')],
        ['Policy decision', esc(pretty(data.policy_decision?.decision) || 'Pending')]])}
      <div class="button-row">
        ${available.includes('approve') && data.proposal_version ? '<button class="button primary" data-do="approve">Review mock recovery</button>' : ''}
        ${available.includes('escalate') ? '<button class="button" data-do="escalate">Escalate</button>' : ''}
      </div></section>
    ${recordedOutcome || data.action_history?.length ? `<section class="panel inset"><h2>Outcome</h2>
      <p>${resolved ? chip('Mock recovery verified', 'success') : esc(pretty(recordedOutcome) || 'Action recorded; verification pending')}</p>
      ${(data.action_history || []).map(row => `<p class="meta">${esc(pretty(row.action_type))} · ${esc(pretty(row.status))} · ${when(row.created_at)}</p>`).join('')}
    </section>` : ''}
    ${data.outcome?.customer_message ? `<section class="panel inset"><h2>Customer update</h2>
      <p>${esc(data.outcome.customer_message)}</p></section>` : ''}
    </aside>`;
}

function aiBrief(brief, label) {
  if (!brief) return '';
  const source = brief.engine === 'llm' ? `AI · ${esc(brief.model || 'model')}` : 'Rules engine';
  return `<section class="panel ai-brief" aria-label="${esc(label)}"><div class="ai-head">
      <span class="ai-mark" aria-hidden="true">✦</span><h2>${esc(label)}</h2>
      <span class="chip ${brief.engine === 'llm' ? 'ai' : ''}">${source}${brief.fallback_used ? ' · AI unavailable' : ''}</span></div>
    <p class="ai-summary">${brief.summary.map(esc).join('<br>')}</p>
    ${brief.tips?.length ? `<ul class="ai-tips">${brief.tips.map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : ''}
  </section>`;
}

function detail(data) {
  const tabs = [['overview', 'Overview'], ['investigation', 'Investigation'], ['timeline', 'Timeline']];
  const tab = tabs.some(([id]) => id === params.get('tab')) ? params.get('tab') : 'overview';
  return `<div class="page-head"><div><a href="/dashboard/incidents">← Incidents</a>
    <div class="detail-title"><h1>${esc(title(data))}</h1>${badge(data.severity)}${badge(data.state)}</div>
    <p class="meta"><span class="mono">${esc(data.id)}</span> · Detected ${when(data.created_at)}</p></div></div>
    <nav class="tabs" aria-label="Incident views">${tabs.map(([id, label]) =>
      `<a href="${incidentUrl(data.id)}?tab=${id}"${id === tab ? ' aria-current="page"' : ''}>${label}</a>`).join('')}</nav>
    ${aiBrief(data.ai_brief, 'AI brief')}
    <div class="columns detail-columns"><div class="stack">${tab === 'timeline' ? timeline(data) :
      tab === 'investigation' ? investigation(data) + timeline(data) : evidence(data) + investigation(data)}</div>
    ${recovery(data)}</div>`;
}

const WF_W = 168, WF_H = 84;
let workflowData;
function wfNodes(wf) {
  const c = wf.config, amount = money((c.escalate_above_amount || 0) * 100, 'INR');
  return [
    {id: 'trigger', x: 20, y: 150, kind: 'trigger', icon: '⚡', title: 'Merchant webhook', sub: 'Payment + order events'},
    {id: 'grace', x: 248, y: 150, kind: 'logic', icon: '⏱', title: 'Wait', sub: `Grace period ${c.grace_seconds}s`},
    {id: 'check', x: 476, y: 150, kind: 'logic', icon: '⑂', title: 'IF order missing', sub: 'Reconcile states'},
    {id: 'verify', x: 704, y: 150, kind: 'action', icon: '⛨', title: 'Verify payment', sub: 'Provider re-check'},
    {id: 'ai', x: 932, y: 150, kind: 'ai', icon: '✦', title: 'AI agent', sub: c.model ? c.model.model : 'Rules engine'},
    {id: 'policy', x: 1160, y: 150, kind: 'logic', icon: '⚖', title: 'Policy gate', sub: `Over ${amount} → human`},
    {id: 'human', x: 1400, y: 40, kind: 'human', icon: '☺', title: 'Human approval', sub: 'Support lead'},
    {id: 'refund', x: 1628, y: 40, kind: 'action', icon: '↺', title: 'Mock refund', sub: 'Idempotent, once'},
    {id: 'outcome', x: 1856, y: 40, kind: 'action', icon: '✓', title: 'Verify outcome', sub: 'Read refund back'},
    {id: 'notify', x: 2084, y: 40, kind: 'ai', icon: '✉', title: 'Notify customer', sub: 'Chatbot answers'},
    {id: 'dismissed', x: 1628, y: 210, kind: 'end', icon: '■', title: 'No refund', sub: 'Order appeared'},
    {id: 'escalate', x: 1400, y: 290, kind: 'human', icon: '⇪', title: 'Escalate', sub: 'Human team + evidence'},
  ];
}
const WF_EDGES = [
  ['trigger', 'grace'], ['grace', 'check'], ['check', 'verify'], ['verify', 'ai'], ['ai', 'policy'],
  ['policy', 'human', 'needs approval'], ['policy', 'escalate', 'escalate'], ['human', 'refund'],
  ['refund', 'outcome'], ['outcome', 'notify'], ['human', 'dismissed', 'order appeared'],
];
const WF_INFO = {
  trigger: wf => ['Trigger · Merchant webhook', `POST /events receives payment.succeeded, payment.failed and order.created. Only allowlisted fields are accepted; card numbers, CVV and OTPs are rejected. ${wf.extra.duplicates_ignored} replayed webhook(s) ignored so far.`],
  grace: wf => ['Wait · Grace period', `Waits ${wf.config.grace_seconds} seconds after a confirmed payment before deciding the order is missing, so slow orders and retries never raise a false alarm.`],
  check: () => ['IF · Order missing?', 'Deterministic reconciliation: payment succeeded but no matching order, or one order charged twice. Each failure opens exactly one incident.'],
  verify: wf => ['Action · Verify with payment provider', `Re-reads the provider’s authoritative status instead of trusting a log line. If the provider is unreachable the case is parked, never guessed (${wf.extra.parked} parked so far).`],
  ai: wf => ['AI agent · Explain and recommend', wf.config.model ? `Model: ${wf.config.model.provider} · ${wf.config.model.model}. Writes a plain explanation citing the refund policy and recommends one action from an allowlist. Falls back to the rules engine on any failure (${wf.extra.llm_runs} AI run(s)).` : 'No AI key configured: the deterministic rules engine writes the explanation and recommendation. Add an Ollama key to switch to the AI model.'],
  policy: wf => ['Switch · Company policy', `Escalates when the amount is over ${money(wf.config.escalate_above_amount * 100, 'INR')}, confidence is below ${wf.config.min_confidence}, or the action is not allowed. Requires approval for: ${wf.config.approval_required_for.map(pretty).join(', ')}.`],
  human: wf => ['Human · Approval', `A support lead reviews the evidence and approves or escalates. ${wf.extra.approved} approval(s) so far. Money never moves on the AI’s word alone.`],
  refund: () => ['Action · Mock refund', 'Re-checks the order and payment right before acting, claims an idempotency key, then refunds exactly once. Simulated: no real money moves.'],
  outcome: () => ['Action · Verify outcome', 'Reads the refund status back from the provider. Only a settled refund resolves the incident.'],
  notify: () => ['Chatbot · Notify customer', 'When the customer asks “where is my order?”, the assistant answers from the resolved case, often before they would have complained.'],
  dismissed: () => ['End · No refund needed', 'If the order shows up between detection and approval, the refund is cancelled and the incident closes safely.'],
  escalate: () => ['Human · Escalate', 'High-value, low-confidence or unknown cases go to a human team with the full evidence and audit trail.'],
};
const plural = n => `${n} ${n === 1 ? 'item' : 'items'}`;
function wfCanvas(wf) {
  const nodes = wfNodes(wf), at = Object.fromEntries(nodes.map(n => [n.id, n]));
  const edges = WF_EDGES.map(([from, to, label]) => {
    const a = at[from], b = at[to], x1 = a.x + WF_W, y1 = a.y + WF_H / 2, x2 = b.x, y2 = b.y + WF_H / 2;
    const mx = (x1 + x2) / 2, my = (y1 + y2) / 2, n = wf.counts[to] || 0;
    const tag = `${label ? label + ' · ' : ''}${plural(n)}`;
    return `<g class="wf-edge${n ? ' has' : ''}" data-edge="${from}-${to}">
      <path d="M${x1} ${y1} C${x1 + 45} ${y1}, ${x2 - 45} ${y2}, ${x2} ${y2}" marker-end="url(#wf-arrow)"/>
      <text x="${mx}" y="${my - 8}" text-anchor="middle">${esc(tag)}</text></g>`;
  }).join('');
  const boxes = nodes.map(n => `<g class="wf-node k-${n.kind}" data-do="node" data-node="${n.id}" tabindex="0" role="button"
      aria-label="${esc(n.title)}: ${plural(wf.counts[n.id] || 0)}. Show details" transform="translate(${n.x} ${n.y})">
      <rect class="wf-box" width="${WF_W}" height="${WF_H}" rx="14"/><rect class="wf-stripe" width="6" height="${WF_H}" rx="3"/>
      <circle class="wf-icon" cx="30" cy="30" r="15"/><text class="wf-glyph" x="30" y="35" text-anchor="middle">${n.icon}</text>
      <text class="wf-title" x="52" y="27">${esc(n.title)}</text>
      <text class="wf-sub" x="16" y="62">${esc(n.sub)}</text>
      <g class="wf-count"><rect x="${WF_W - 34}" y="-10" width="40" height="22" rx="11"/>
      <text x="${WF_W - 14}" y="5" text-anchor="middle">${wf.counts[n.id] || 0}</text></g></g>`).join('');
  return `<svg class="wf-svg" viewBox="0 0 2270 400" width="2270" height="400" role="group" aria-label="Recovery workflow">
    <defs><marker id="wf-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 0 L10 5 L0 10 z"/></marker></defs>${edges}${boxes}</svg>`;
}

function automation(data, wf) {
  workflowData = wf;
  const workflow = data.workflow, last = wf.last_run;
  const stats = [['Runs', wf.counts.check], ['AI analyses', wf.counts.ai], ['Refunds', wf.counts.refund],
    ['Escalations', wf.counts.escalate], ['Webhooks deduped', wf.extra.duplicates_ignored]];
  return `${head('Automations', 'The live recovery workflow. Counts come from the audit log of every run.',
      `<div class="button-row">${chip('Active', 'success')}<button class="button" data-do="fit" aria-pressed="false">Fit to screen</button><button class="button primary" data-do="replay"${last.path.length ? '' : ' disabled'}>▶ Replay last run</button></div>`)}
    <section class="panel wf-panel"><div class="panel-head"><div><h2>Payment confirmed, merchant order missing</h2>
      <p class="meta">${last.incident_id ? `Last run: <a href="${incidentUrl(last.incident_id)}">${esc(last.incident_id)}</a>` : 'No runs yet: simulate a checkout in the customer demo'} · Click any node for details</p></div></div>
      <div class="wf-stats">${stats.map(([k, v]) => `<div><strong>${esc(v)}</strong><span class="muted">${esc(k)}</span></div>`).join('')}</div>
      <div class="wf-scroll">${wfCanvas(wf)}</div>
      <div class="wf-legend">${[['trigger', 'Trigger'], ['logic', 'Logic'], ['ai', 'AI'], ['action', 'Action'], ['human', 'Human']]
        .map(([k, l]) => `<span><i class="k-${k}"></i>${l}</span>`).join('')}</div></section>
    <div class="columns"><section class="panel inset" id="wf-detail" aria-live="polite"><h2>Node details</h2>
      <p class="muted">Select a node in the workflow to see what it does and how it is configured.</p></section>
    <section class="panel inset"><h2>Policy</h2>${facts([
      ['Grace period', `${esc(workflow.grace_seconds)} seconds`],
      ['Allowed actions', esc(workflow.allowed_actions.map(pretty).join(', ') || 'None')],
      ['Requires approval', esc(workflow.approval_required_for.map(pretty).join(', ') || 'None')],
      ['Recovery mode', chip(workflow.mock_actions_only ? 'Mock actions only' : 'Unknown', 'info')],
    ])}</section></div>`;
}

function showNode(id) {
  const info = WF_INFO[id] && workflowData ? WF_INFO[id](workflowData) : null;
  if (!info) return;
  document.querySelectorAll('.wf-node').forEach(n => n.classList.toggle('selected', n.dataset.node === id));
  document.querySelector('#wf-detail').innerHTML = `<h2>${esc(info[0])}</h2><p>${esc(info[1])}</p>
    <p class="meta">${plural(workflowData.counts[id] || 0)} passed through this node.</p>`;
}

async function replayRun() {
  const steps = workflowData?.last_run.path || [];
  document.querySelectorAll('.wf-node, .wf-edge').forEach(n => n.classList.remove('active', 'done'));
  for (let i = 0; i < steps.length; i++) {
    const node = document.querySelector(`.wf-node[data-node="${steps[i]}"]`);
    const edge = i ? document.querySelector(`.wf-edge[data-edge="${steps[i - 1]}-${steps[i]}"]`) : null;
    edge?.classList.add('active');
    node?.classList.add('active');
    if (node && !document.querySelector('.wf-scroll').classList.contains('fit')) node.scrollIntoView({behavior: 'smooth', block: 'nearest', inline: 'center'});
    showNode(steps[i]);
    await new Promise(resolve => setTimeout(resolve, 750));
    node?.classList.replace('active', 'done');
    edge?.classList.replace('active', 'done');
  }
}

function integrations(data) {
  const model = data.integrations.model;
  const example = `POST ${data.integrations.event_api.path}\nX-API-Key: <merchant-api-key>\nContent-Type: application/json`;
  return `${head('Integrations', 'Provider state and merchant event intake.')}
    <div class="columns"><section class="panel inset"><h2>Payments and model</h2>${health(data.integrations)}
      ${facts([['Last verified Razorpay webhook', when(data.integrations.payment_provider.last_verified_webhook_at)],
        ['Model provider', model.configured ? `${esc(pretty(model.provider))} · Configured` : 'Not configured · Rules fallback'],
        ['AI features', esc((model.features || []).map(pretty).join(', ') || 'None')],
        ['AI tokens today', model.usage_today ? `${esc(model.usage_today.total_tokens.toLocaleString('en-IN'))} of ${esc(model.usage_today.daily_budget.toLocaleString('en-IN'))} · ${esc(model.usage_today.calls)} calls${model.budget_reached ? ' · budget reached, rules in use' : ''}` : 'Not used'],
        ['SDK', 'Node.js · available on the website']])}</section>
      <section class="panel inset"><h2>Merchant Event API</h2><p class="muted">Send merchant events from your server.</p>
        <pre class="code-block" id="endpoint-example">${esc(example)}</pre><button class="button" data-do="copy">Copy example</button>
      </section></div>`;
}

function controls(data) {
  if (!data.storefront_enabled || !currentSession.demoAdmin) {
    return `${head('Demo controls', 'Enable the storefront and configure a server-side demo administrator to use these controls.')}`;
  }
  return `${head('Demo controls', 'Scenario changes apply to the next simulated checkout.')}
    <div class="panel inset login"><form id="scenario" class="stack">
      <label>Scenario<select name="scenario"><option value="normal">Normal checkout</option>
        <option value="order_write_skipped">Skip merchant order creation</option></select></label>
      <div class="button-row"><button class="button primary">Apply scenario</button>
        <button type="button" class="button" data-do="reconcile">Run reconciliation</button></div>
    </form></div>`;
}


const analyticsColumns = [
  ['audit_events', 'Audit events'], ['detected', 'Detected'], ['escalated', 'Escalated'],
  ['resolved', 'Resolved'], ['verified_mock_refunds', 'Verified mock refunds'],
];
const resolutionTime = seconds => seconds == null ? 'Unavailable' :
  new Intl.NumberFormat(undefined, {
    style: 'unit', unit: seconds < 60 ? 'second' : 'minute', maximumFractionDigits: 1,
  }).format(seconds < 60 ? seconds : seconds / 60);

function analyticsFilter(start, end) {
  return `<form action="/dashboard/analytics" class="button-row" aria-label="Analytics dates">
    <label>Start date (UTC)<input type="date" name="start" value="${esc(start)}" required></label>
    <label>End date (UTC)<input type="date" name="end" value="${esc(end)}" required></label>
    <button class="button primary">Apply dates</button>
  </form>`;
}

function auditAnalytics(report) {
  const {totals, daily, start, end} = report;
  const peak = Math.max(1, ...daily.map(row => row.audit_events));
  const cards = analyticsColumns.map(([key, label]) =>
    `<div class="panel inset"><span class="muted">${esc(label)}</span><h2>${esc(totals[key])}</h2></div>`).join('');
  return head('Analytics', 'Audit activity and incident outcomes in UTC.') + `
    <div class="stack">
      <section class="panel inset">
        ${analyticsFilter(start, end)}
        <button class="button" data-do="export-analytics" data-start="${esc(start)}" data-end="${esc(end)}">Download CSV</button>
      </section>
      ${totals.audit_events === 0 ? '<p class="notice">No audit activity in this date range.</p>' : ''}
      <div class="q-analytics-cards">${cards}<div class="panel inset">
        <span class="muted">Median time to resolution</span>
        <h2>${esc(resolutionTime(totals.median_resolution_seconds))}</h2>
        <p class="muted">Based on ${esc(totals.resolution_samples)} completed cases with valid timestamps.</p>
      </div></div>
      <section class="panel inset">
        <h2>Daily activity</h2>
        <p class="muted">Incident outcomes count once per case. Refunds shown here are simulated.</p>
        <div class="q-analytics-table"><table class="table">
          <thead><tr><th scope="col">Date (UTC)</th>${analyticsColumns.map(([, label]) =>
            `<th scope="col">${esc(label)}</th>`).join('')}<th scope="col">Median resolution</th></tr></thead>
          <tbody>${daily.map(row => `<tr><th scope="row">${esc(row.date)}</th>
            <td>${esc(row.audit_events)} <meter aria-label="Daily audit activity" min="0" max="${peak}" value="${row.audit_events}"></meter></td>
            ${analyticsColumns.slice(1).map(([key]) => `<td>${esc(row[key])}</td>`).join('')}
            <td>${esc(resolutionTime(row.median_resolution_seconds))}</td></tr>`).join('')}</tbody>
        </table></div>
      </section>
    </div>`;
}

function paint(element, html, force) {
  if (html === lastRender) return;
  if (!force && element.contains(document.activeElement)) return;
  element.innerHTML = html;
  lastRender = html;
}

async function loadWorkspace(force = false) {
  const request = ++workspaceRequest;
  const view = document.querySelector('#view');
  const feedback = document.querySelector('#feedback');
  try {
    let html;
    if (path.startsWith('/dashboard/incidents/')) {
      const incident = await api('/incidents/' + encodeURIComponent(path.split('/').at(-1)));
      if (request !== workspaceRequest) return;
      currentIncident = incident;
      html = detail(currentIncident);
    } else if (path === '/dashboard/incidents') {
      const filters = new URLSearchParams();
      for (const key of ['q', 'state', 'severity']) if (params.get(key)) filters.set(key, params.get(key));
      let rows = await api('/incidents?' + filters);
      if (params.get('group') === 'open') {
        rows = rows.filter(row => ['awaiting_approval', 'escalated', 'action_executed'].includes(row.state));
      }
      html = head('Incidents', 'Search and review recorded cases.') + queue(rows, Boolean(filters.size || params.get('group')), true);
    } else if (path === '/dashboard/analytics') {
      const filters = new URLSearchParams();
      for (const key of ['start', 'end']) if (params.has(key)) filters.set(key, params.get(key));
      html = auditAnalytics(await api('/analytics?' + filters));
    } else if (path === '/dashboard') {
      const [data, rows] = await Promise.all([api('/workspace'), api('/incidents')]);
      html = head('Overview', 'Monitor and review customer-impacting incidents.', '<a class="button primary" href="/demo">Open demo</a>') +
        `<div class="stack">${aiBrief(data.insights, 'AI insights')}${metrics(data.metrics)}${queue(rows.slice(0, 6))}
        <div class="columns">${activity(data.recent_activity)}
        <section class="panel inset"><h2>Integration health</h2>${health(data.integrations)}
          <a href="/dashboard/integrations">View integrations</a></section></div></div>`;
    } else {
      const [data, wf] = await Promise.all([api('/workspace'),
        path === '/dashboard/automations' ? api('/workflow') : null]);
      if (path === '/dashboard/automations') html = automation(data, wf);
      if (path === '/dashboard/integrations') html = integrations(data);
      if (path === '/dashboard/demo') html = controls(data);
    }
    if (request !== workspaceRequest) return;
    if (html) paint(view, html, force);
    if (failures) notice(feedback, '');
    failures = 0;
  } catch (error) {
    if (request !== workspaceRequest) return;
    if (error.status === 401) {
      currentSession = {};
      lastRender = undefined;
      workspaceShell();
      login();
      return;
    }
    failures++;
    if (path === '/dashboard/analytics' && error.status === 422) {
      paint(view, head('Analytics', error.message)
        + analyticsFilter(params.get('start'), params.get('end')), true);
      return;
    }
    if (!lastRender) paint(view, `<section class="panel inset"><h1>${error.status === 404 && path.startsWith('/dashboard/incidents/') ? 'Incident not found' : 'Workspace data unavailable'}</h1>
      <p class="muted">${esc(error.message)}${error.status === 404 && !path.startsWith('/dashboard/incidents/') ? ' The backend may be an older version: close every Qubix window and run start-qubix.bat again.' : ''}</p><div class="button-row"><button class="button" data-do="retry">Retry</button>
      <a href="/dashboard/incidents">Open incidents</a></div></section>`, true);
    else notice(feedback, 'Could not refresh. Showing the last available data.', 'error');
  }
}

function schedule() {
  clearTimeout(pollTimer);
  if (document.hidden) return;
  const refresh = path === '/demo' && checkoutId ? loadCheckout :
    currentSession.signedIn && ['/dashboard', '/dashboard/incidents', '/dashboard/automations'].some(route => path === route || path.startsWith('/dashboard/incidents/'))
      ? loadWorkspace : null;
  if (!refresh) return;
  pollTimer = setTimeout(async () => {
    await refresh();
    schedule();
  }, Math.min(30000, 4000 * 2 ** failures));
}

async function openWorkspace() {
  try {
    currentSession = await api('/session');
    workspaceShell();
    if (currentSession.signedIn) await loadWorkspace(true);
    else login();
    schedule();
  } catch (error) {
    workspaceShell();
    login();
    notice(document.querySelector('#feedback'), error.message, 'error');
  }
}

function customerShell() {
  app.innerHTML = `<header class="site-header"><div class="wrap header-row">${brand}<a class="button" href="/">Back to website</a></div></header>
    <main id="main" class="wrap customer">${chip('Simulation · No real funds transferred', 'info')}
      ${head('Customer demo', 'Try the merchant checkout and ask support about your order.')}
      <p id="feedback" class="notice" role="status"></p>
      <div class="columns"><section id="product-card">${skeleton}</section>
        <div class="stack"><section class="panel inset" id="checkout-state"><h2>Order status</h2><p class="muted">Start a checkout to see its status.</p></section>
        <section class="panel inset chat" id="chat" hidden><h2>Customer support</h2>
          <div id="messages" class="chat-log" role="log" aria-live="polite" aria-label="Conversation"></div>
          <form id="support" class="stack"><label>Your question<textarea name="message" maxlength="1000" required>Where is my order?</textarea></label>
            <div class="button-row"><button class="button primary">Send question</button>
              <button class="button" type="button" data-do="human">Request human review</button></div>
          </form></section></div></div>
    </main>`;
}

async function loadCustomer() {
  customerShell();
  try {
    const [product, session] = await Promise.all([api('/storefront/product'), api('/customer-session')]);
    const card = document.querySelector('#product-card');
    card.innerHTML = `<section class="panel inset"><h2>${esc(product.name)}</h2>
      <p class="price">${esc(money(product.amount_paise, product.currency))}</p>
      <button class="button primary" data-do="checkout" data-sku="${esc(product.sku)}">Simulate checkout</button></section>`;
    checkoutId = session.checkoutId;
    if (checkoutId) await loadCheckout();
    schedule();
  } catch (error) {
    document.querySelector('#product-card').innerHTML = `<section class="panel inset"><h2>Demo checkout unavailable</h2>
      <p class="muted">${esc(error.message)}</p><button class="button" data-do="retry">Retry</button></section>`;
  }
}

const checkoutRoute = () => '/storefront/checkouts/' + encodeURIComponent(checkoutId);

async function loadCheckout() {
  if (!checkoutId) return;
  const id = checkoutId;
  try {
    const state = await api(checkoutRoute());
    if (id !== checkoutId) return;
    document.querySelector('#checkout-state').innerHTML = `<h2>Order status</h2>${facts([
      ['Payment', chip(pretty(state.payment_status), state.payment_status === 'confirmed' ? 'success' : 'warning')],
      ['Merchant order', chip(pretty(state.order_status), state.order_status === 'confirmed' ? 'success' : 'warning')],
      ...(state.merchant_order_id ? [['Order reference', `<span class="mono">${esc(state.merchant_order_id)}</span>`]] : []),
      ...(state.mock_refund_status ? [['Recovery', chip('Mock refund recorded', 'success')]] : []),
      ...(state.case ? [['Support case', `${badge(state.case.state)} <span class="mono">${esc(state.case.id)}</span>`]] : []),
    ])}`;
    document.querySelector('#chat').hidden = false;
    if (failures) notice(document.querySelector('#feedback'), '');
    failures = 0;
  } catch (error) {
    if (id !== checkoutId) return;
    failures++;
    if (error.status === 404 || error.status === 401) {
      checkoutId = undefined;
      document.querySelector('#chat').hidden = true;
      document.querySelector('#checkout-state').innerHTML = '<h2>Order status</h2><p class="muted">Start a checkout to see its status.</p>';
    }
    notice(document.querySelector('#feedback'), error.message, 'error');
  }
}

async function ask(message) {
  const id = checkoutId;
  const result = await api(checkoutRoute() + '/support', {method: 'POST', body: {message}});
  if (id !== checkoutId) return;
  const log = document.querySelector('#messages');
  const question = document.createElement('p');
  question.className = 'question';
  question.textContent = message;
  const answer = document.createElement('p');
  answer.textContent = result.reply;
  log.append(question, answer);
  await loadCheckout();
}

let reviewAction;
let reviewVersion;
let submittingReview = false;

function openReview(action) {
  const dialog = document.querySelector('#review');
  if (!currentIncident?.allowed_operations?.includes(action)) return;
  reviewAction = action;
  reviewVersion = currentIncident.proposal_version;
  const approve = action === 'approve';
  document.querySelector('#review-title').textContent = approve ? 'Review mock refund' : 'Escalate incident';
  const evidence = currentIncident.evidence || {};
  document.querySelector('#review-body').innerHTML = approve ?
    `<p>Review the payment and merchant-order evidence before approving the policy-controlled action.</p>
     ${facts([['Payment', esc(pretty(evidence.provider_verified_status) || 'Unknown')],
       ['Merchant order at detection', evidence.order_found === false ? 'Missing' : evidence.order_found ? 'Found' : 'Unknown'],
       ['Policy', esc(pretty(currentIncident.policy_decision?.decision) || 'Unknown')]])}
     <p class="muted">Simulation · No real money will move.</p>` :
    '<p>This queues the case for human review.</p><label>Escalation note<textarea name="note" maxlength="500"></textarea></label>';
  const confirm = document.querySelector('#confirm-review');
  confirm.textContent = approve ? 'Approve mock refund' : 'Escalate case';
  notice(document.querySelector('#review-feedback'), '');
  dialog.oncancel = event => { if (submittingReview) event.preventDefault(); };
  dialog.showModal();
}

async function submitReview(form) {
  const dialog = document.querySelector('#review');
  const output = document.querySelector('#review-feedback');
  const feedback = document.querySelector('#feedback');
  const incidentId = currentIncident.id;
  const action = reviewAction;
  const cancel = dialog.querySelector('[data-do="cancel-review"]');
  submittingReview = true;
  cancel.disabled = true;
  try {
    const result = await api('/incidents/' + encodeURIComponent(incidentId) + '/' + action, {
      method: 'POST',
      body: action === 'approve' ? {proposal_version: reviewVersion} : {note: new FormData(form).get('note')},
    });
    dialog.close();
    await loadWorkspace(true);
    const message = result.state === 'resolved' && result.outcome?.result === 'refund_settled' ?
      'Mock recovery verified.' : result.state === 'escalated' ? 'Case escalated.' :
      `Case updated · ${labels[result.state]?.[0] || pretty(result.state)}.`;
    notice(feedback, message, 'success');
    document.querySelector('.tabs [aria-current]')?.focus();
  } catch (error) {
    if (error.status === 409) {
      dialog.close();
      await loadWorkspace(true);
      notice(feedback, 'The case changed while you were reviewing it. The incident has been refreshed.', 'error');
      document.querySelector('.tabs [aria-current]')?.focus();
    } else {
      notice(output, error.message, 'error');
    }
  } finally {
    submittingReview = false;
    cancel.disabled = false;
  }
}

async function withButton(button, action, output) {
  if (!button || button.disabled) return;
  button.disabled = true;
  try { await action(); } catch (error) { notice(output, error.message, 'error'); }
  finally { button.disabled = false; }
}

app.addEventListener('submit', event => {
  const form = event.target;
  if (!['login', 'review-form', 'scenario', 'support'].includes(form.id)) return;
  event.preventDefault();
  const values = new FormData(form);
  const output = form.querySelector('[role=status]') || document.querySelector('#feedback');
  const button = event.submitter || form.querySelector('button[type=submit], button:not([type])');
  const commands = {
    login: async () => {
      const signedIn = await api('/session', {method: 'POST', body: {key: values.get('key')}});
      if (signedIn.token) store.set('sessionStorage', 'qubix_session', signedIn.token);
      location.reload();
    },
    'review-form': () => submitReview(form),
    scenario: async () => {
      const result = await api('/storefront/scenario', {method: 'PUT', body: {scenario: values.get('scenario')}});
      notice(output, `Scenario saved · ${pretty(result.scenario)}.`, 'success');
    },
    support: async () => {
      const message = String(values.get('message')).trim();
      if (message.length < 2) throw new Error('Enter a question.');
      notice(output, '');
      await ask(message);
    },
  };
  void withButton(button, commands[form.id], output);
});

app.addEventListener('click', event => {
  const button = event.target.closest('[data-do]');
  if (!button) return;
  const output = document.querySelector('#feedback');
  const commands = {
    approve: () => openReview('approve'), escalate: () => openReview('escalate'),
    'cancel-review': () => document.querySelector('#review').close(),
    logout: async () => {
      await api('/session', {method: 'DELETE'});
      store.set('sessionStorage', 'qubix_session', null);
      location.reload();
    },
    retry: async () => { if (path === '/demo') await loadCustomer(); else await loadWorkspace(true); schedule(); },
    'export-analytics': async () => {
      const query = new URLSearchParams({start: button.dataset.start, end: button.dataset.end});
      const file = await api('/analytics/export.csv?' + query, {download: true});
      const url = URL.createObjectURL(file);
      const download = document.createElement('a');
      download.href = url;
      download.download = 'qubix-audit-analytics.csv';
      document.body.append(download);
      download.click();
      download.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    },
    copy: async () => {
      await navigator.clipboard.writeText(document.querySelector('#endpoint-example').textContent);
      notice(output, 'Endpoint example copied.', 'success');
    },
    reconcile: async () => {
      const result = await api('/storefront/reconcile', {method: 'POST'});
      notice(output, `${result.opened.length} new ${result.opened.length === 1 ? 'incident' : 'incidents'}. The configured grace period still applies.`, 'success');
    },
    checkout: async () => {
      notice(output, '');
      const created = await api('/storefront/checkouts', {method: 'POST', body: {sku: button.dataset.sku}});
      if (created.checkout_session) store.set('localStorage', 'qubix_checkout', created.checkout_session);
      checkoutId = created.checkout_id;
      document.querySelector('#messages').replaceChildren();
      await loadCheckout();
      schedule();
    },
    human: async () => { notice(output, ''); await ask('I would like human support.'); },
    node: () => showNode(button.dataset.node),
    replay: () => replayRun(),
    fit: () => {
      const fit = document.querySelector('.wf-scroll').classList.toggle('fit');
      button.setAttribute('aria-pressed', String(fit));
      button.textContent = fit ? 'Actual size' : 'Fit to screen';
    },
  };
  if (commands[button.dataset.do]) void withButton(button, commands[button.dataset.do], output);
});

app.addEventListener('keydown', event => {
  const node = event.target.closest?.('[data-do="node"]');
  if (node && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); showNode(node.dataset.node); }
});
function connectScreen() {
  document.title = 'Connect · Qubix';
  app.innerHTML = `<header class="site-header"><div class="wrap header-row">${brand}<a class="button" href="/">Back to website</a></div></header>
    <main id="main" class="wrap section"><div class="panel inset login"><h1>Connect to a Qubix server</h1>
      <p class="muted">This hosted page runs the Qubix app, but the incidents, payments and chat live on a Qubix server.
      Open the link printed by <code>start-qubix-public.bat</code>, or paste the server address below.</p>
      <form id="connect" class="stack"><label>Server address<input name="server" type="url" required placeholder="https://example.trycloudflare.com"></label>
      <div><button class="button primary">Connect</button></div><p class="notice" role="status"></p></form></div></main>`;
  document.querySelector('#connect').addEventListener('submit', event => {
    event.preventDefault();
    const origin = serverOrigin(new FormData(event.target).get('server'));
    const status = event.target.querySelector('[role=status]');
    if (!origin) return notice(status, 'Enter an https:// address.', 'error');
    store.set('localStorage', 'qubix_server', origin);
    location.reload();
  });
}

document.addEventListener('visibilitychange', schedule);
if (path === '/') {
  app.append(document.querySelector('#landing').content.cloneNode(true));
  const install = document.querySelector('#sdk-install');
  if (install) install.textContent = `npm install ${location.origin}/downloads/qubix-sdk-0.1.0.tgz`;
  app.addEventListener('click', async event => {
    const copy = event.target.closest('[data-copy]');
    if (!copy) return;
    try {
      await navigator.clipboard.writeText(document.getElementById(copy.dataset.copy).textContent);
      copy.textContent = 'Copied';
    } catch { copy.textContent = 'Select and copy'; }
    setTimeout(() => { copy.textContent = 'Copy'; }, 1600);
  });
}
else if (hosted && !apiBase) connectScreen();
else if (path === '/demo') {
  document.title = 'Customer demo · Qubix';
  void loadCustomer();
} else {
  document.title = 'Support workspace · Qubix';
  void openWorkspace();
}
