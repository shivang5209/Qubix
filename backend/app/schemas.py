"""API data contracts. Keep in sync with docs/API_CONTRACT.md."""
from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

EventType = Literal["payment.succeeded", "payment.failed", "order.created"]


class EventIn(BaseModel):
    """Minimal, allowlisted event. No card data, OTPs, passwords or raw logs."""

    event_id: str = Field(..., min_length=1, examples=["evt_demo_001"])
    event_type: EventType
    occurred_at: str = Field(..., examples=["2026-12-09T13:00:00Z"])
    tenant_id: str = Field(..., examples=["demo_shop"])
    transaction_ref: Optional[str] = Field(None, examples=["txn_demo_123"])
    order_ref: Optional[str] = Field(None, examples=["order_demo_456"])
    customer_ref: Optional[str] = Field(None, examples=["cust_demo_789"])
    amount: Optional[float] = Field(None, ge=0, allow_inf_nan=False, examples=[1499.0])
    currency: Optional[str] = Field("INR", examples=["INR"])
    provider_status: Optional[str] = Field(None, examples=["success"])
    error_code: Optional[str] = None
    duration_ms: Optional[int] = None
    correlation_id: Optional[str] = Field(None, examples=["corr_demo_001"])

    model_config = {"extra": "forbid"}  # reject unexpected (possibly sensitive) fields

    @field_validator("occurred_at")
    @classmethod
    def valid_timestamp(cls, value: str) -> str:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError("occurred_at must include a timezone")
        return dt.astimezone(timezone.utc).isoformat()

    @model_validator(mode="after")
    def required_business_fields(self):
        if not self.event_id.strip():
            raise ValueError("event_id must not be blank")
        if self.event_type.startswith("payment."):
            if not self.transaction_ref or not self.transaction_ref.strip():
                raise ValueError("payment events require transaction_ref")
            if self.event_type == "payment.succeeded" and self.amount is None:
                raise ValueError("successful payments require amount")
        if self.event_type == "order.created" and (not self.order_ref or not self.order_ref.strip()):
            raise ValueError("order.created requires order_ref")
        return self


class EventAck(BaseModel):
    status: Literal["accepted", "duplicate_ignored"]
    event_id: str


class ActorIn(BaseModel):
    actor: str = Field("support_lead@demo_shop", examples=["support_lead@demo_shop"])
    note: Optional[str] = None
    proposal_version: int | None = Field(default=None, ge=1)


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., max_length=2000)


class SupportQueryIn(BaseModel):
    customer_ref: str = Field(..., examples=["cust_demo_789"])
    message: str = Field(..., min_length=1, max_length=2000, examples=["My money was deducted, where is my order?"])
    # Optional recent conversation, used only by the optional AI reply mode for context.
    history: list[ChatTurn] = Field(default_factory=list, max_length=12)
