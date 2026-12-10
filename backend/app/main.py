"""FastAPI app. Run: uvicorn backend.app.main:app --reload  (from the repo root)"""
import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse

from . import actions, config, detection, gateway, llm, mock_scenarios, storefront, support
from . import state_machine as sm
from .db import connect, init_db, reset_db, row_to_incident
from .ingest import ingest_event
from .schemas import ActorIn, EventAck, EventIn, SupportQueryIn

STATIC = Path(__file__).parent / "static"


async def _detection_loop():
    while True:
        await asyncio.sleep(config.DETECTION_INTERVAL_SECONDS)
        try:
            await asyncio.to_thread(detection.run_detection)
        except Exception as exc:  # keep the loop alive in the demo
            print(f"[detection] error: {exc}")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    task = asyncio.create_task(_detection_loop()) if config.DETECTION_INTERVAL_SECONDS > 0 else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="SA02 Proactive Agentic Support", version="0.1.0-mvp", lifespan=lifespan)
app.include_router(storefront.router)


def tenant(x_api_key: str | None = Header(None)) -> str:
    tenant_id = config.tenant_for_key(x_api_key)
    if not tenant_id:
        raise HTTPException(401, "missing or invalid X-API-Key")
    return tenant_id


@app.get("/health")
def health():
    return {"status": "ok", "gateway_reachable": gateway.is_reachable(),
            "configured_agent_engine": "llm" if llm.enabled() else "rules",
            "llm": llm.status(),
            "analysis_status": "See each incident for its actual engine and fallback status."}


@app.get("/")
def dashboard():
    return FileResponse(STATIC / "index.html")


# ---- Event intake -------------------------------------------------------------
@app.post("/events", response_model=EventAck, status_code=202)
def post_event(event: EventIn, tenant_id: str = Depends(tenant)):
    if event.tenant_id != tenant_id:
        raise HTTPException(403, "tenant_id does not match API key")
    return EventAck(status=ingest_event(event), event_id=event.event_id)


# ---- Incidents ----------------------------------------------------------------
@app.get("/incidents")
def list_incidents(state: str | None = None, severity: str | None = None, q: str | None = None,
                   tenant_id: str = Depends(tenant)):
    sql, args = "SELECT * FROM incidents WHERE tenant_id=?", [tenant_id]
    if state:
        sql, args = sql + " AND state=?", args + [state]
    if severity:
        sql, args = sql + " AND severity=?", args + [severity]
    if q:
        sql += " AND (instr(lower(id), lower(?)) > 0 OR instr(lower(transaction_ref), lower(?)) > 0)"
        args.extend([q, q])
    with connect() as conn:
        rows = conn.execute(sql + " ORDER BY updated_at DESC, id", args).fetchall()
    return [row_to_incident(r) for r in rows]


@app.get("/workspace")
def workspace(tenant_id: str = Depends(tenant)):
    with connect() as conn:
        rows = conn.execute("SELECT state, COUNT(*) AS count FROM incidents WHERE tenant_id=? GROUP BY state",
                            (tenant_id,)).fetchall()
        activity = conn.execute(
            """SELECT a.incident_id, a.step, a.ts FROM audit_log a
               JOIN incidents i ON i.id=a.incident_id WHERE i.tenant_id=? ORDER BY a.id DESC LIMIT 15""",
            (tenant_id,),
        ).fetchall()
        last_received = conn.execute("SELECT MAX(received_at) FROM events WHERE tenant_id=?",
                                     (tenant_id,)).fetchone()[0]
    counts = {r["state"]: r["count"] for r in rows}
    cfg = config.TENANTS[tenant_id]
    return {
        "mode": "simulation",
        "metrics": {
            "scope": "all_recorded_incidents", "counts_overlap": True,
            "open": sum(counts.get(s, 0) for s in sm.OPEN_STATES - {sm.DETECTED, sm.VERIFICATION_PENDING}),
            "needs_review": counts.get(sm.AWAITING_APPROVAL, 0),
            "resolved": counts.get(sm.RESOLVED, 0),
            "escalated": counts.get(sm.ESCALATED, 0),
        },
        "recent_activity": [dict(row) for row in activity],
        "workflow": {
            "id": "ORDER_NOT_CREATED_AFTER_PAYMENT", "grace_seconds": cfg["grace_period_seconds"],
            "allowed_actions": cfg["allowed_actions"], "approval_required_for": cfg["approval_required_for"],
            "read_only": True, "mock_actions_only": True,
        },
        "integrations": {
            "event_api": {"path": "/events", "last_received_at": last_received},
            "payment_provider": {"mode": "simulation", "reachable": gateway.is_reachable(),
                                 "razorpay_configured": False, "last_verified_webhook_at": None},
            "model": {"provider": llm.status()["provider"] if llm.enabled() else None,
                      "model": llm.status()["model"] if llm.enabled() else None,
                      "configured": llm.enabled(), "health": "unknown"},
        },
        "storefront_enabled": config.STOREFRONT_DEMO_ENABLED,
    }


@app.get("/incidents/{inc_id}")
def get_incident(inc_id: str, tenant_id: str = Depends(tenant)):
    inc = detection.get_incident(inc_id)
    if not inc or inc["tenant_id"] != tenant_id:
        raise HTTPException(404, "incident not found")
    with connect() as conn:
        log = conn.execute("SELECT actor, step, detail, ts FROM audit_log WHERE incident_id=? ORDER BY id",
                           (inc_id,)).fetchall()
        ledger = conn.execute("SELECT action_type, status, result, created_at FROM actions WHERE incident_id=?",
                              (inc_id,)).fetchall()
        inc["proposal_version"] = actions.proposal_version(conn, inc_id)
    inc["audit_log"] = [{**dict(r), "detail": json.loads(r["detail"]) if r["detail"] and r["detail"][0] in "{[" else r["detail"]}
                        for r in log]
    inc["action_history"] = [{**dict(r), "result": json.loads(r["result"]) if r["result"] else None}
                             for r in ledger]
    inc["allowed_operations"] = []
    if inc["state"] == sm.AWAITING_APPROVAL and (inc["policy_decision"] or {}).get("action") == "mock_refund":
        if not ledger:
            inc["allowed_operations"].append("approve")
    if sm.ESCALATED in sm.TRANSITIONS.get(inc["state"], set()):
        inc["allowed_operations"].append("escalate")
    return inc


def _guard(inc_id: str, tenant_id: str):
    inc = detection.get_incident(inc_id)
    if not inc or inc["tenant_id"] != tenant_id:
        raise HTTPException(404, "incident not found")


@app.post("/incidents/{inc_id}/approve")
def approve(inc_id: str, body: ActorIn, tenant_id: str = Depends(tenant)):
    _guard(inc_id, tenant_id)
    try:
        return actions.approve(inc_id, body.actor, body.proposal_version)
    except actions.ActionError as exc:
        raise HTTPException(exc.status_code, str(exc))


@app.post("/incidents/{inc_id}/escalate")
def escalate(inc_id: str, body: ActorIn, tenant_id: str = Depends(tenant)):
    _guard(inc_id, tenant_id)
    try:
        return actions.escalate(inc_id, body.actor, body.note)
    except actions.ActionError as exc:
        raise HTTPException(exc.status_code, str(exc))


# ---- Customer support (SA02 chatbot path) --------------------------------------
@app.post("/support/query")
def support_query(body: SupportQueryIn, tenant_id: str = Depends(tenant)):
    return support.handle_query(tenant_id, body.customer_ref, body.message,
                                [t.model_dump() for t in body.history])


# ---- Demo controls (MOCK; would not exist in production) -----------------------
def require_nonproduction_demo():
    if config.APP_ENV not in {"development", "test", "demo"}:
        raise HTTPException(404, "demo controls are disabled")


@app.post("/detection/run", dependencies=[Depends(require_nonproduction_demo)])
def run_detection(fast_forward_seconds: int = 0, _t: str = Depends(tenant)):
    """Run the reconciler now. fast_forward_seconds simulates time passing (demo only)."""
    now = datetime.now(timezone.utc) + timedelta(seconds=fast_forward_seconds)
    return detection.run_detection(now)


@app.get("/demo/scenarios")
def list_scenarios():
    return mock_scenarios.SCENARIOS


@app.post("/demo/scenarios/{name}", dependencies=[Depends(require_nonproduction_demo)])
def run_scenario(name: str, _t: str = Depends(tenant)):
    try:
        return mock_scenarios.run(name)
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@app.post("/demo/gateway", dependencies=[Depends(require_nonproduction_demo)])
def set_gateway(reachable: bool, _t: str = Depends(tenant)):
    gateway.set_reachable(reachable)
    return {"gateway_reachable": reachable}


@app.post("/demo/reset", dependencies=[Depends(require_nonproduction_demo)])
def demo_reset(_t: str = Depends(tenant)):
    reset_db()
    gateway.reset()
    return {"status": "reset"}


# Branded prototype can also run on the backend origin without a Node server.
FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


@app.get("/prototype/")
def prototype():
    return FileResponse(FRONTEND / "index.html")


@app.get("/prototype/{asset}")
def prototype_asset(asset: str):
    if asset not in {"app.js", "styles.css"}:
        raise HTTPException(404, "asset not found")
    return FileResponse(FRONTEND / asset)
