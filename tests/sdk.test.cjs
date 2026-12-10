// The Node SDK against the real FastAPI backend.
const {test, before, after} = require('node:test');
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {mkdtempSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {Qubix, QubixError} = require('../sdk/node');

const base = 'http://127.0.0.1:8191';
const H = {'X-API-Key': 'demo-key-123'};
let backend;

before(async () => {
  backend = spawn(process.env.SA02_PYTHON || 'python', ['-m', 'uvicorn', 'backend.app.main:app', '--port', '8191'], {
    env: {...process.env, SA02_DB: join(mkdtempSync(join(tmpdir(), 'qubix-sdk-')), 'sdk.db'),
      SA02_DETECTION_INTERVAL: '0', SA02_SKIP_DOTENV: '1', SA02_LLM_PROVIDER: 'none', SA02_DEMO_KEY: 'demo-key-123'},
    stdio: 'ignore',
  });
  for (let i = 0; i < 80; i++) {
    try { if ((await fetch(base + '/health')).ok) return; } catch {}
    await new Promise(r => setTimeout(r, 250));
  }
  throw new Error('backend did not start');
});
after(() => backend?.kill());

const qubix = new Qubix({apiKey: 'demo-key-123', tenantId: 'demo_shop', baseUrl: base});
const detect = () => fetch(base + '/detection/run?fast_forward_seconds=60', {method: 'POST', headers: H}).then(r => r.json());
const incidents = () => fetch(base + '/incidents', {headers: H}).then(r => r.json());

test('payment without an order becomes an incident; with an order it does not', async () => {
  await qubix.paymentSucceeded({transactionRef: 'txn_sdk_ok', orderRef: 'ord_sdk_ok', customerRef: 'cust_ok', amount: 999});
  await qubix.orderCreated({orderRef: 'ord_sdk_ok', transactionRef: 'txn_sdk_ok', customerRef: 'cust_ok'});
  await qubix.paymentSucceeded({transactionRef: 'txn_sdk_lost', orderRef: 'ord_sdk_lost', customerRef: 'cust_lost', amount: 1499});
  await detect();
  const refs = (await incidents()).map(i => i.transaction_ref);
  assert.ok(refs.includes('txn_sdk_lost'));
  assert.ok(!refs.includes('txn_sdk_ok'));
});

test('the same eventId is accepted once, then reported as a duplicate', async () => {
  const first = await qubix.paymentFailed({eventId: 'evt_webhook_42', transactionRef: 'txn_retry', errorCode: 'BANK_TIMEOUT'});
  const again = await qubix.paymentFailed({eventId: 'evt_webhook_42', transactionRef: 'txn_retry', errorCode: 'BANK_TIMEOUT'});
  assert.equal(first.duplicate, false);
  assert.equal(again.duplicate, true);
});

test('unknown or sensitive fields never leave the client', async () => {
  await assert.rejects(qubix.paymentSucceeded({transactionRef: 't', amount: 1, cardNumber: '4111111111111111'}),
    error => error instanceof QubixError && /Unsupported field "cardNumber"/.test(error.message));
  await assert.rejects(qubix.paymentSucceeded({transactionRef: 't'}), /amount is required/);
});

test('a wrong API key fails fast without retrying', async () => {
  let calls = 0;
  const counting = (...args) => { calls++; return fetch(...args); };
  const bad = new Qubix({apiKey: 'wrong', tenantId: 'demo_shop', baseUrl: base, fetch: counting});
  await assert.rejects(bad.orderCreated({orderRef: 'x'}), error => error.status === 401);
  assert.equal(calls, 1);
});

test('network errors are retried with the same eventId', async () => {
  const ids = [];
  let calls = 0;
  const flaky = async (url, init) => {
    ids.push(JSON.parse(init.body).event_id);
    if (++calls < 3) throw new TypeError('fetch failed');
    return fetch(url, init);
  };
  const client = new Qubix({apiKey: 'demo-key-123', tenantId: 'demo_shop', baseUrl: base, fetch: flaky, retries: 2});
  const result = await client.orderCreated({orderRef: 'ord_flaky'});
  assert.equal(result.status, 'accepted');
  assert.equal(new Set(ids).size, 1);
  assert.equal(calls, 3);
});

test('ask() returns the support assistant reply for a detected case', async () => {
  const reply = await qubix.ask('cust_lost', 'My money was deducted, where is my order?');
  assert.equal(reply.proactively_detected, true);
  assert.ok(reply.reply.length > 10);
});
