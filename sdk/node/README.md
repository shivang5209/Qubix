# qubix-sdk (Node.js)

Send payment and order events to Qubix. Qubix reconciles them and catches customers who paid but
got no order, before they complain. Zero dependencies, Node 18+.

## Install

```bash
npm install https://<your-qubix-site>/downloads/qubix-sdk-0.1.0.tgz
```

or download the zip from the Qubix website and `npm install ./qubix-sdk-0.1.0`.

## Use

```js
const {Qubix} = require('qubix-sdk');
const qubix = new Qubix({
  apiKey: process.env.QUBIX_API_KEY,   // server-side only
  tenantId: 'demo_shop',
  baseUrl: 'http://127.0.0.1:8000',
});

// 1. In your payment webhook handler
await qubix.paymentSucceeded({
  eventId: webhook.id,                 // makes replays safe
  transactionRef: payment.id,
  orderRef: order.id,
  customerRef: customer.id,
  amount: 1499,
});

// 2. Where your app actually writes the order
await qubix.orderCreated({orderRef: order.id, transactionRef: payment.id, customerRef: customer.id});
```

That is the whole integration. If `orderCreated` never arrives within the grace period, Qubix opens an
incident, verifies the payment with the provider and starts the recovery workflow.

## Notes

- **Don't block checkout on Qubix.** Call it after responding to the customer, or `.catch()` errors.
- **Retries are safe.** Network errors and 5xx are retried with the same `eventId`; Qubix ignores duplicates.
- **Only allowlisted fields are sent.** Unknown fields throw before anything leaves your server; never pass card data.
- `qubix.paymentFailed({...})` for failed attempts and `qubix.ask(customerRef, message)` for the support assistant.

Simulation prototype: payments and refunds in the Qubix demo are mocked.
