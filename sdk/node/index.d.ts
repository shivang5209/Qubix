export interface QubixOptions {
  apiKey: string;
  tenantId: string;
  baseUrl?: string;
  timeoutMs?: number;
  retries?: number;
  fetch?: typeof fetch;
}
export interface EventFields {
  eventId?: string;
  occurredAt?: string | Date;
  transactionRef?: string;
  orderRef?: string;
  customerRef?: string;
  amount?: number;
  currency?: string;
  providerStatus?: string;
  errorCode?: string;
  durationMs?: number;
  correlationId?: string;
}
export interface SendResult { status: 'accepted' | 'duplicate_ignored'; eventId: string; duplicate: boolean; }
export type EventType = 'payment.succeeded' | 'payment.failed' | 'order.created';
export class QubixError extends Error { status?: number; detail?: unknown; }
export class Qubix {
  constructor(options: QubixOptions);
  paymentSucceeded(data: EventFields & { transactionRef: string; amount: number }): Promise<SendResult>;
  paymentFailed(data: EventFields & { transactionRef: string }): Promise<SendResult>;
  orderCreated(data: EventFields & { orderRef: string }): Promise<SendResult>;
  send(eventType: EventType, data?: EventFields): Promise<SendResult>;
  ask(customerRef: string, message: string, history?: { role: 'user' | 'assistant'; content: string }[]): Promise<{
    reply: string; intent: string; case_id: string | null; case_state: string | null; proactively_detected: boolean; engine?: string;
  }>;
}
