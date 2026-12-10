const tabButtons = [...document.querySelectorAll('.showcase-tab')];

function activateTab(button, moveFocus = false) {
  tabButtons.forEach((tab) => {
    const selected = tab === button;
    tab.classList.toggle('active', selected);
    tab.setAttribute('aria-selected', String(selected));
    tab.tabIndex = selected ? 0 : -1;
    const panel = document.getElementById(tab.getAttribute('aria-controls'));
    panel.hidden = !selected;
    panel.classList.toggle('active', selected);
  });
  if (moveFocus) button.focus();
}

tabButtons.forEach((button, index) => {
  button.addEventListener('click', () => activateTab(button));
  button.addEventListener('keydown', (event) => {
    let next = index;
    if (event.key === 'ArrowRight') next = (index + 1) % tabButtons.length;
    else if (event.key === 'ArrowLeft') next = (index - 1 + tabButtons.length) % tabButtons.length;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = tabButtons.length - 1;
    else return;
    event.preventDefault();
    activateTab(tabButtons[next], true);
  });
});

const menuToggle = document.querySelector('.menu-toggle');
const primaryNav = document.querySelector('.primary-nav');
menuToggle.addEventListener('click', () => {
  const open = menuToggle.getAttribute('aria-expanded') !== 'true';
  menuToggle.setAttribute('aria-expanded', String(open));
  menuToggle.setAttribute('aria-label', open ? 'Close navigation' : 'Open navigation');
  primaryNav.classList.toggle('open', open);
});
primaryNav.querySelectorAll('a').forEach((link) => link.addEventListener('click', () => {
  primaryNav.classList.remove('open');
  menuToggle.setAttribute('aria-expanded', 'false');
  menuToggle.setAttribute('aria-label', 'Open navigation');
}));


const apiBase = location.pathname.startsWith('/prototype') ? '' : '/api';
const demoKey = new URLSearchParams(location.search).get('key') || 'demo-key-123';
let selectedIncident = null;
let epoch = 0;
let refreshing = false;
let resetting = false;
let sending = false;
let providerUp = true;
const $ = id => document.getElementById(id);
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g,
  c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
const status = message => { $('app-status').textContent = message; };
const inr = new Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR'});
const money = value => value === null || value === undefined || value === '' ? '' : inr.format(Number(value));

async function api(path, method = 'GET', body) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch(apiBase + path, {
      method, signal: controller.signal,
      headers: {'X-API-Key': demoKey, 'Content-Type': 'application/json'},
      ...(body === undefined ? {} : {body: JSON.stringify(body)})
    });
    let data;
    try { data = await response.json(); }
    catch { throw new Error('Backend returned an unreadable response (HTTP ' + response.status + ').'); }
    if (!response.ok) throw new Error('HTTP ' + response.status + ': ' +
      (typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail || data)));
    return data;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('Request timed out. Check the backend and try again.');
    throw error;
  } finally { clearTimeout(timer); }
}

let chatHistory = [];

function bubble(text, kind, meta) {
  const element = document.createElement('div');
  element.className = 'bubble ' + kind;
  element.textContent = text;
  if (meta) {
    const small = document.createElement('small');
    small.className = 'bubble-meta';
    small.textContent = meta;
    element.append(small);
  }
  document.querySelector('.chat-body').append(element);
  element.scrollIntoView({block: 'nearest', behavior: 'smooth'});
  return element;
}

function replyMeta(result) {
  const parts = [result.engine === 'llm' ? 'AI reply' + (result.model ? ' · ' + result.model : '') : 'Standard reply'];
  if (result.fallback_used) parts.push('AI unavailable, standard reply used');
  if (result.proactively_detected) parts.push('we found this before you wrote');
  return parts.join(' · ');
}

async function sendChat(message) {
  if (sending || resetting || !message.trim()) return;
  sending = true;
  $('send-message').disabled = true;
  const version = epoch;
  bubble(message, 'user');
  const typing = bubble('Typing…', 'bot typing');
  try {
    const result = await api('/support/query', 'POST', {
      customer_ref: $('customer-ref').value.trim(), message, history: chatHistory.slice(-6)
    });
    typing.remove();
    if (version !== epoch) return;
    bubble(result.reply, 'bot', replyMeta(result));
    chatHistory.push({role: 'user', content: message}, {role: 'assistant', content: result.reply});
    $('case-status').textContent = result.case_id
      ? result.case_id + ' · ' + result.case_state.replaceAll('_', ' ')
      : 'Answered from knowledge base';
    $('chat-message').value = '';
    status('Customer response received from the backend.');
    await refresh();
  } finally {
    typing.remove();
    sending = false;
    $('send-message').disabled = false;
  }
}

function renderIncidents(items) {
  $('incident-list').innerHTML = items.length ? items.map(item =>
    '<button class="incident-item" data-incident="' + escapeHtml(item.id) + '">' +
    '<strong>' + escapeHtml(item.type.replaceAll('_', ' ')) + '</strong><br>' +
    escapeHtml(item.id) + ' · ' + escapeHtml(item.state.replaceAll('_', ' ')) +
    ' · ' + escapeHtml(money(item.amount)) + '</button>').join('')
    : '<p>No incidents. Simulate an event and run detection.</p>';
  $('metric-total').textContent = String(items.length);
  for (const [id, state] of [['metric-resolved','resolved'],
      ['metric-approval','awaiting_approval'], ['metric-escalated','escalated']]) {
    $(id).textContent = String(items.filter(item => item.state === state).length);
  }
  if (selectedIncident && !items.some(item => item.id === selectedIncident)) {
    selectedIncident = null;
    $('incident-detail').innerHTML = '';
  }
}

async function openIncident(id) {
  selectedIncident = id;
  const version = epoch;
  const incident = await api('/incidents/' + encodeURIComponent(id));
  if (version !== epoch || selectedIncident !== id) return;
  const analysis = incident.analysis || {};
  const policy = incident.policy_decision || {};
  $('incident-detail').innerHTML =
    '<h3>' + escapeHtml(incident.id) + '</h3>' +
    '<p><strong>' + escapeHtml(incident.state.replaceAll('_', ' ')) + '</strong></p>' +
    '<p>' + escapeHtml(analysis.explanation || 'Waiting for verification.') + '</p>' +
    '<p>Actual analysis: ' + escapeHtml(analysis.engine || 'not run') +
    ' · Confidence: ' + escapeHtml(analysis.confidence ?? 'not available') + '</p>' +
    (analysis.fallback_used ? '<p class="fallback-notice">' + escapeHtml(analysis.fallback_reason) + '</p>' : '') +
    '<p>Policy: ' + escapeHtml(policy.decision || 'pending') + ' · ' +
    escapeHtml((policy.reasons || []).join('; ')) + '</p>' +
    '<p>Sources: ' + escapeHtml((analysis.policy_sources || []).join(', ')) + '</p>' +
    (incident.state === 'awaiting_approval'
      ? '<div class="incident-actions"><button data-action="approve">Approve mock refund</button><button data-action="escalate">Escalate to human</button></div>' : '') +
    '<details><summary>Evidence</summary><pre>' + escapeHtml(JSON.stringify(incident.evidence, null, 2)) + '</pre></details>' +
    (incident.outcome ? '<h4>Mock outcome</h4><pre>' + escapeHtml(JSON.stringify(incident.outcome, null, 2)) + '</pre>' : '') +
    '<details><summary>Audit trail</summary><pre>' +
    escapeHtml((incident.audit_log || []).map(entry => entry.ts + ' · ' + entry.actor + ' · ' + entry.step).join('\n')) +
    '</pre></details>';
}

async function refresh() {
  if (refreshing || resetting) return;
  refreshing = true;
  const version = epoch;
  try {
    const [health, items] = await Promise.all([api('/health'), api('/incidents')]);
    if (version !== epoch) return;
    providerUp = health.gateway_reachable;
    const ai = health.llm || {};
    $('connection-status').textContent = 'Backend connected · ' +
      (ai.enabled ? 'AI on (' + ai.provider + ' · ' + ai.model + ')' : 'rules mode (no AI key)');
    $('gateway-toggle').textContent = providerUp ? 'Simulate provider outage' : 'Restore provider';
    $('gateway-toggle').setAttribute('aria-pressed', String(!providerUp));
    renderIncidents(items);
    if (selectedIncident) await openIncident(selectedIncident);
  } catch (error) {
    if (version === epoch) {
      $('connection-status').textContent = 'Backend unavailable';
      status(error.message);
    }
  } finally { refreshing = false; }
}

async function resetDemo() {
  if (resetting) return;
  resetting = true;
  epoch++;
  try {
    await api('/demo/reset', 'POST', {});
    selectedIncident = null;
    $('incident-detail').innerHTML = '';
    document.querySelectorAll('.chat-body .bubble').forEach(item => item.remove());
    chatHistory = [];
    $('case-status').textContent = 'No case selected';
    renderIncidents([]);
    status('Demo reset. Payments and refunds are simulated; no real money moves.');
  } finally {
    epoch++;
    resetting = false;
    await refresh();
  }
}

function on(element, event, handler) {
  element.addEventListener(event, async event => {
    try { await handler(event); }
    catch (error) { status(error.message); }
  });
}
on($('chat-form'), 'submit', async event => {
  event.preventDefault();
  await sendChat($('chat-message').value.trim());
});
const quickMessages = {orders: 'My money was deducted, where is my order?',
  support: 'I want to talk to a human', refund: 'What is the refund policy?'};
document.querySelectorAll('[data-chat]').forEach(button =>
  on(button, 'click', () => sendChat(quickMessages[button.dataset.chat])));
on($('simulate-event'), 'click', async () => {
  if (resetting) return;
  const name = $('demo-scenario').value;
  await api('/demo/scenarios/' + encodeURIComponent(name), 'POST', {});
  status(name === 'silent_failure' || name === 'high_value_failure'
    ? 'Simulated ' + name.replaceAll('_', ' ') + '. Qubix waits a 15 s grace period, then flags it automatically, or click Fast-forward to check now.'
    : 'Simulated ' + name.replaceAll('_', ' ') + '. Detection runs automatically every few seconds.');
  await refresh();
});
on($('run-detection'), 'click', async () => {
  if (resetting) return;
  const result = await api('/detection/run?fast_forward_seconds=60', 'POST', {});
  status('Detection complete: ' + result.opened.length + ' opened; ' +
    result.reverified.length + ' reverified.');
  await refresh();
});
on($('gateway-toggle'), 'click', async () => {
  await api('/demo/gateway?reachable=' + String(!providerUp), 'POST', {});
  status(providerUp ? 'Mock provider is unavailable.' : 'Mock provider restored. Run detection again.');
  await refresh();
});
on($('reset-demo'), 'click', resetDemo);
on($('refresh-data'), 'click', refresh);
on($('incident-list'), 'click', async event => {
  const button = event.target.closest('[data-incident]');
  if (button) await openIncident(button.dataset.incident);
});
on($('incident-detail'), 'click', async event => {
  const button = event.target.closest('[data-action]');
  if (!button || !selectedIncident || resetting) return;
  button.disabled = true;
  try {
    await api('/incidents/' + encodeURIComponent(selectedIncident) + '/' + button.dataset.action,
      'POST', {actor: 'support_lead@demo_shop', note: 'Requested in Qubix prototype'});
    status('Case updated. All payment actions are mocked.');
    await refresh();
  } finally { button.disabled = false; }
});
document.getElementById('year').textContent = new Date().getFullYear();
status('Connecting to the backend. All payment actions are mocked.');
let connectedOnce = false;
refresh().then(() => {
  if (!connectedOnce && $('connection-status').textContent.startsWith('Backend connected')) {
    connectedOnce = true;
    status('Live demo connected. Payments and refunds are simulated; no real money moves.');
  }
});
setInterval(refresh, 3000);
