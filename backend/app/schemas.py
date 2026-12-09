"""API data contracts. Keep in sync with docs/API_CONTRACT.md."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

EventType = Literal["payment.succeeded", "payment.failed", "order.created"]


class EventIn(BaseModel):
    """Minimal, allowlisted event. No card data, OTPs, passwords or raw logs."""

    event_id: str = Field(..., examples=["evt_demo_001"])
    event_type: EventType
    occurred_at: str = Field(..., examples=["2026-12-09T13:00:00Z"])
    tenant_id: str = Field(..., examples=["demo_shop"])
    transaction_ref: Optional[str] = Field(None, examples=["txn_demo_123"])
    order_ref: Optional[str] = Field(None, examples=["order_demo_456"])
    customer_ref: Optional[str] = Field(None, examples=["cust_demo_789"])
    amount: Optional[float] = Field(None, ge=0, examples=[1499.0])
    currency: Optional[str] = Field("INR", examples=["INR"])
    provider_status: Optional[str] = Field(None, examples=["success"])
    error_code: Optional[str] = None
    duration_ms: Optional[int] = None
    correlation_id: Optional[str] = Field(None, examples=["corr_demo_001"])

    model_config = {"extra": "forbid"}  # reject unexpected (possibly sensitive) fields


class EventAck(BaseModel):
    status: Literal["accepted", "duplicate_ignored"]
    event_id: str


class ActorIn(BaseModel):
    actor: str = Field("support_lead@demo_shop", examples=["support_lead@demo_shop"])
    note: Optional[str] = None


class SupportQueryIn(BaseModel):
    customer_ref: str = Field(..., examples=["cust_demo_789"])
    message: str = Field(..., min_length=2, examples=["My money was deducted, where is my order?"])
