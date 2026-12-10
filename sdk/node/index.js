'use strict';
// Qubix Node.js SDK: zero dependencies, Node 18+ (uses the built-in fetch).
// Sends the three events Qubix reconciles: payment.succeeded, payment.failed, order.created.
const {randomUUID} = require('node:crypto');

const FIELDS = {
  transactionRef: 'transaction_ref', orderRef: 'order_ref', customerRef: 'customer_ref',
  amount: 'amount', currency: 'currency', providerStatus: 'provider_status',
  errorCode: 'error_code', durationMs: 'duration_ms', correlationId: 'correlation_id',
};

class QubixError extends Error {
  constructor(message, status, detail) {
    super(message);
    this.name = 'QubixError';
    this.status = status;
    this.detail = detail;
  }
}

class Qubix {
  /**
   * @param {object} options
   * @param {string} options.apiKey   Server-side key from your Qubix workspace. Never ship it to a browser.
   * @param {string} options.tenantId Your Qubix tenant id, e.g. "demo_shop".
   * @param {string} [options.baseUrl] Qubix API URL. Default http://127.0.0.1:8000.
   * @param {number} [options.timeoutMs] Per-request timeout. Default 5000.
   * @param {number} [options.retries] Retries on network errors and 5xx. Default 2.
   */
  constructor({apiKey, tenantId, baseUrl = 'http://127.0.0.1:8000', timeoutMs = 5000, retries = 2, fetch: fetchImpl} = {}) {
    if (!apiKey) throw new QubixError('apiKey is required');
    if (!tenantId) throw new QubixError('tenantId is required');
    this.apiKey = apiKey;
    this.tenantId = tenantId;
    this.baseUrl = baseUrl.replace(/\/$/, '');
    this.timeoutMs = timeoutMs;
    this.retries = retries;
    this.fetch = fetchImpl || globalThis.fetch;
    if (typeof this.fetch !== 'function') throw new QubixError('fetch is unavailable: use Node 18 or newer');
  }

  /** A payment was captured. Qubix expects a matching order.created within the grace period. */
  async paymentSucceeded(data) {
    require_(data, ['transactionRef', 'amount']);
    return this.send('payment.succeeded', {currency: 'INR', providerStatus: 'success', ...data});
  }

  /** A payment attempt failed. A later success for the same transactionRef is treated as a retry, not a failure. */
  async paymentFailed(data) {
    require_(data, ['transactionRef']);
    return this.send('payment.failed', {currency: 'INR', ...data});
  }

  /** The order was written. Send it from the code path that actually creates the order. */
  async orderCreated(data) {
    require_(data, ['orderRef']);
    return this.send('order.created', data);
  }

  /**
   * Low-level: send any supported event.
   * Pass eventId (for example your payment provider's webhook id) to make retries and replays safe:
   * Qubix ignores an eventId it has already seen.
   */
  async send(eventType, {eventId, occurredAt, ...data} = {}) {
    const body = {
      event_id: eventId || 'evt_' + randomUUID(),
      event_type: eventType,
      occurred_at: toIso(occurredAt),
      tenant_id: this.tenantId,
    };
    for (const [key, value] of Object.entries(data)) {
      if (!(key in FIELDS)) throw new QubixError(`Unsupported field "${key}". Qubix accepts only: ${Object.keys(FIELDS).join(', ')}.`);
      if (value !== undefined) body[FIELDS[key]] = value;
    }
    const result = await this.request('POST', '/events', body);
    return {status: result.status, eventId: body.event_id, duplicate: result.status === 'duplicate_ignored'};
  }

  /** Ask the Qubix support assistant on behalf of a customer (server-side). */
  async ask(customerRef, message, history = []) {
    return this.request('POST', '/support/query', {customer_ref: customerRef, message, history});
  }

  async request(method, path, body) {
    let lastError;
    for (let attempt = 0; attempt <= this.retries; attempt++) {
      if (attempt) await new Promise(resolve => setTimeout(resolve, 250 * 2 ** (attempt - 1)));
      let response;
      try {
        response = await this.fetch(this.baseUrl + path, {
          method,
          headers: {'Content-Type': 'application/json', 'X-API-Key': this.apiKey},
          body: JSON.stringify(body),
          signal: AbortSignal.timeout(this.timeoutMs),
        });
      } catch (error) {
        lastError = new QubixError(`Could not reach Qubix at ${this.baseUrl} (${error.name})`);
        continue; // network error or timeout: safe to retry, the eventId stays the same
      }
      let data = {};
      try { data = await response.json(); } catch {}
      if (response.ok) return data;
      const detail = data.detail;
      lastError = new QubixError(`Qubix rejected the request (HTTP ${response.status})`, response.status, detail);
      if (response.status < 500) throw lastError; // 4xx will not succeed on retry
    }
    throw lastError;
  }
}

function require_(data, keys) {
  for (const key of keys) {
    if (!data || data[key] === undefined || data[key] === null || data[key] === '') {
      throw new QubixError(`${key} is required`);
    }
  }
}

function toIso(value) {
  if (!value) return new Date().toISOString();
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.valueOf())) throw new QubixError('occurredAt is not a valid date');
  return date.toISOString();
}

module.exports = {Qubix, QubixError};
