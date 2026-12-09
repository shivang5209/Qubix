"""Customer-scoped simulation for the SA02 storefront."""
import hashlib
import secrets
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from . import config, detection, support
from .db import connect, now_iso
from .ingest import apply_event
from .schemas import EventIn

TENANT = "demo_shop"
PRODUCT = {"sku": "demo-headphones", "name": "Demo Headphones", "amount_paise": 50000, "currency": "INR"}
bearer = HTTPBearer(auto_error=False)


def require_demo():
    if not config.STOREFRONT_DEMO_ENABLED:
        raise HTTPException(404, "storefront demo is disabled")


router = APIRouter(prefix="/storefront", dependencies=[Depends(require_demo)])


def require_admin(x_demo_admin_key: str = Header(default="")):
    expected = config.STOREFRONT_ADMIN_KEY
    if not expected or not secrets.compare_digest(x_demo_admin_key.encode(), expected.encode()):
        raise HTTPException(403, "demo admin access required")


class CheckoutIn(BaseModel):
    model_config = {"extra": "forbid"}
    sku: Literal["demo-headphones"]


class ScenarioIn(BaseModel):
    scenario: Literal["normal", "order_write_skipped"]


class QueryIn(BaseModel):
    message: str = Field(min_length=2, max_length=1000)


def customer_ref(token: str) -> str:
    return "demo_" + hashlib.sha256(token.encode()).hexdigest()


@router.get("/product")
def storefront_product():
    return {**PRODUCT, "mode": "simulation"}


@router.put("/scenario", dependencies=[Depends(require_admin)])
def set_scenario(body: ScenarioIn):
    with connect() as conn:
        conn.execute("INSERT OR REPLACE INTO demo_settings (name, value) VALUES ('scenario', ?)", (body.scenario,))
    return body


@router.post("/reconcile", dependencies=[Depends(require_admin)])
def reconcile():
    return detection.run_detection()


@router.post("/checkouts", status_code=201)
def checkout(body: CheckoutIn, response: Response):
    token = secrets.token_urlsafe(32)
    checkout_id = f"checkout_{uuid.uuid4().hex}"
    attrs = {
        "tenant_id": TENANT, "transaction_ref": checkout_id, "order_ref": f"order_{checkout_id}",
        "customer_ref": customer_ref(token), "currency": PRODUCT["currency"],
        "amount": PRODUCT["amount_paise"] / 100, "occurred_at": now_iso(),
        "correlation_id": checkout_id,
    }
    with connect() as conn:
        setting = conn.execute("SELECT value FROM demo_settings WHERE name='scenario'").fetchone()
        skip_order = bool(setting and setting["value"] == "order_write_skipped")
        apply_event(conn, EventIn(event_id=f"{checkout_id}_payment", event_type="payment.succeeded", **attrs))
        if not skip_order:
            apply_event(conn, EventIn(event_id=f"{checkout_id}_order", event_type="order.created", **attrs))
    response.headers["Cache-Control"] = "no-store"
    return {"checkout_id": checkout_id, "checkout_token": token,
            "mode": "simulation", "product": {**PRODUCT, "sku": body.sku}}


def load_checkout(checkout_id: str, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if credentials is None:
        raise HTTPException(401, "checkout bearer token required", headers={"WWW-Authenticate": "Bearer"})
    owner = customer_ref(credentials.credentials)
    with connect() as conn:
        row = conn.execute(
            """SELECT p.customer_ref, p.status, p.refund_status, o.order_ref AS merchant_order_id
               FROM payments p LEFT JOIN orders o ON o.tenant_id=p.tenant_id AND o.transaction_ref=p.transaction_ref
               WHERE p.tenant_id=? AND p.transaction_ref=? AND p.customer_ref=?""",
            (TENANT, checkout_id, owner),
        ).fetchone()
        if not row:
            raise HTTPException(404, "checkout not found")
        case = conn.execute(
            """SELECT id, state FROM incidents
               WHERE tenant_id=? AND customer_ref=?
               ORDER BY created_at DESC, rowid DESC LIMIT 1""", (TENANT, owner),
        ).fetchone()
    return {
        "checkout_id": checkout_id, "mode": "simulation",
        "payment_status": "confirmed" if row["status"] == "succeeded" else row["status"],
        "order_status": "confirmed" if row["merchant_order_id"] else "pending",
        "merchant_order_id": row["merchant_order_id"], "mock_refund_status": row["refund_status"],
        "case": dict(case) if case else None, "owner": owner,
    }


@router.get("/checkouts/{checkout_id}")
def checkout_status(response: Response, state: dict = Depends(load_checkout)):
    response.headers["Cache-Control"] = "no-store"
    return {key: value for key, value in state.items() if key != "owner"}


@router.post("/checkouts/{checkout_id}/support")
def query_support(body: QueryIn, response: Response, state: dict = Depends(load_checkout)):
    response.headers["Cache-Control"] = "no-store"
    intent = support.classify(body.message)
    if intent == "human":
        result = support.handle_query(TENANT, state["owner"], body.message)
        return {"reply": "Your demo case is queued for human review.", "case_id": result["case_id"],
                "case_state": result["case_state"], "mode": "simulation"}
    if state["mock_refund_status"] == "mock_refunded":
        reply = "A mock refund was recorded. No money moved."
    elif state["order_status"] == "confirmed":
        reply = "Your simulated payment and demo order are confirmed."
    elif state["case"] and state["case"]["state"] == "escalated":
        reply = "Your demo order is pending. The case is queued for human review."
    else:
        reply = "Your simulated payment is confirmed. The demo order is pending."
    case = state["case"] or {}
    return {"reply": reply, "case_id": case.get("id"), "case_state": case.get("state"), "mode": "simulation"}
