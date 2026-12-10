const app = document.querySelector('#app');
const path = location.pathname.replace(/\/$/, '') || '/';
const params = new URLSearchParams(location.search);
const escapeMap = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const esc = value => String(value ?? '').replace(/[&<>"']/g, char => escapeMap[char]);
const pretty = value => String(value ?? '').toLowerCase().replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
const links = [
  ['/dashboard', 'Overview'], ['/dashboard/incidents', 'Incidents'],
  ['/dashboard/automations', 'Automations'], ['/dashboard/integrations', 'Integrations'],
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
let currentSession = {};
let currentIncident;
let checkoutId;
let pollTimer;
let lastRender;
let failures = 0;
let workspaceRequest = 0;

async function api(route, {method = 'GET', body} = {}) {
  const result = await fetch('/saas-api' + route, {
    method, cache: 'no-store', signal: AbortSignal.timeout(12000),
    ...(body ? {headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {}),
  });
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

function detail(data) {
  const tabs = [['overview', 'Overview'], ['investigation', 'Investigation'], ['timeline', 'Timeline']];
  const tab = tabs.some(([id]) => id === params.get('tab')) ? params.get('tab') : 'overview';
  return `<div class="page-head"><div><a href="/dashboard/incidents">← Incidents</a>
    <div class="detail-title"><h1>${esc(title(data))}</h1>${badge(data.severity)}${badge(data.state)}</div>
    <p class="meta"><span class="mono">${esc(data.id)}</span> · Detected ${when(data.created_at)}</p></div></div>
    <nav class="tabs" aria-label="Incident views">${tabs.map(([id, label]) =>
      `<a href="${incidentUrl(data.id)}?tab=${id}"${id === tab ? ' aria-current="page"' : ''}>${label}</a>`).join('')}</nav>
    <div class="columns detail-columns"><div class="stack">${tab === 'timeline' ? timeline(data) :
      tab === 'investigation' ? investigation(data) + timeline(data) : evidence(data) + investigation(data)}</div>
    ${recovery(data)}</div>`;
}

function automation(data) {
  const workflow = data.workflow;
  return `${head('Automations', 'Read-only workflow and policy configuration.')}
    <div class="columns"><section class="panel"><div class="panel-head"><h2>Payment confirmed, merchant order missing</h2></div>
    <ol class="workflow">${['Receive merchant event', 'Reconcile the expected order', 'Verify with the mock provider',
      'Investigate evidence', 'Evaluate tenant policy', 'Review or escalate', 'Verify mock outcome']
      .map(step => `<li>${step}</li>`).join('')}</ol></section>
    <section class="panel inset"><h2>Policy</h2>${facts([
      ['Grace period', `${esc(workflow.grace_seconds)} seconds`],
      ['Allowed actions', esc(workflow.allowed_actions.map(pretty).join(', ') || 'None')],
      ['Requires approval', esc(workflow.approval_required_for.map(pretty).join(', ') || 'None')],
      ['Recovery mode', chip(workflow.mock_actions_only ? 'Mock actions only' : 'Unknown', 'info')],
    ])}</section></div>`;
}

function integrations(data) {
  const model = data.integrations.model;
  const example = `POST ${data.integrations.event_api.path}\nX-API-Key: <merchant-api-key>\nContent-Type: application/json`;
  return `${head('Integrations', 'Provider state and merchant event intake.')}
    <div class="columns"><section class="panel inset"><h2>Payments and model</h2>${health(data.integrations)}
      ${facts([['Last verified Razorpay webhook', when(data.integrations.payment_provider.last_verified_webhook_at)],
        ['Model provider', model.configured ? `${esc(pretty(model.provider))} · Configured` : 'Not configured · Rules fallback'],
        ['Model health', esc(pretty(model.health))], ['SDK', 'Planned']])}</section>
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
    } else if (path === '/dashboard') {
      const [data, rows] = await Promise.all([api('/workspace'), api('/incidents')]);
      html = head('Overview', 'Monitor and review customer-impacting incidents.', '<a class="button primary" href="/demo">Open demo</a>') +
        `<div class="stack">${metrics(data.metrics)}${queue(rows.slice(0, 6))}
        <div class="columns">${activity(data.recent_activity)}
        <section class="panel inset"><h2>Integration health</h2>${health(data.integrations)}
          <a href="/dashboard/integrations">View integrations</a></section></div></div>`;
    } else {
      const data = await api('/workspace');
      if (path === '/dashboard/automations') html = automation(data);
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
    if (!lastRender) paint(view, `<section class="panel inset"><h1>${error.status === 404 ? 'Incident not found' : 'Workspace unavailable'}</h1>
      <p class="muted">${esc(error.message)}</p><div class="button-row"><button class="button" data-do="retry">Retry</button>
      <a href="/dashboard/incidents">Open incidents</a></div></section>`, true);
    else notice(feedback, 'Could not refresh. Showing the last available data.', 'error');
  }
}

function schedule() {
  clearTimeout(pollTimer);
  if (document.hidden) return;
  const refresh = path === '/demo' && checkoutId ? loadCheckout :
    currentSession.signedIn && ['/dashboard', '/dashboard/incidents'].some(route => path === route || path.startsWith('/dashboard/incidents/'))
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
      await api('/session', {method: 'POST', body: {key: values.get('key')}});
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
    logout: async () => { await api('/session', {method: 'DELETE'}); location.reload(); },
    retry: async () => { if (path === '/demo') await loadCustomer(); else await loadWorkspace(true); schedule(); },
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
      checkoutId = created.checkout_id;
      document.querySelector('#messages').replaceChildren();
      await loadCheckout();
      schedule();
    },
    human: async () => { notice(output, ''); await ask('I would like human support.'); },
  };
  if (commands[button.dataset.do]) void withButton(button, commands[button.dataset.do], output);
});

document.addEventListener('visibilitychange', schedule);
if (path === '/') app.append(document.querySelector('#landing').content.cloneNode(true));
else if (path === '/demo') {
  document.title = 'Customer demo · Qubix';
  void loadCustomer();
} else {
  document.title = 'Support workspace · Qubix';
  void openWorkspace();
}
