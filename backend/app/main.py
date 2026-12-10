"""FastAPI app. Run: uvicorn backend.app.main:app --reload  (from the repo root)"""
import asyncio
import json
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, Response

from . import actions, analytics, config, detection, gateway, insights, llm, mock_scenarios, storefront, support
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


@app.get("/analytics")
def analytics_summary(response: Response, start: date | None = None, end: date | None = None,
                      tenant_id: str = Depends(tenant)):
    response.headers["Cache-Control"] = "no-store"
    return _analytics_report(tenant_id, start, end)


@app.get("/analytics/export.csv")
def analytics_export(start: date | None = None, end: date | None = None,
                     tenant_id: str = Depends(tenant)):
    report = _analytics_report(tenant_id, start, end)
    return Response(analytics.report_csv(report), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="qubix-audit-analytics.csv"',
                             "Cache-Control": "no-store"})


def _analytics_report(tenant_id: str, start: date | None, end: date | None) -> dict:
    try:
        start, end = analytics.report_window(start, end)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return analytics.audit_report(tenant_id, start, end)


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
            "model": {"provider": llm.status()["provider"] if llm.settings()["enabled"] else None,
                      "model": llm.status()["model"] if llm.settings()["enabled"] else None,
                      "configured": llm.settings()["enabled"], "health": "unknown",
                      "usage_today": llm.status()["usage_today"], "budget_reached": llm.status()["budget_reached"],
                      "features": sorted(llm.usage()["features"])},
        },
        "storefront_enabled": config.STOREFRONT_DEMO_ENABLED,
        "insights": insights.workspace_brief(tenant_id),
    }


@app.get("/workflow")
def workflow(tenant_id: str = Depends(tenant)):
    """Live view of the recovery workflow: per-node counts from the audit log, plus the latest run's path."""
    with connect() as conn:
        def n(sql, *args):
            return conn.execute(sql, args).fetchone()[0] or 0

        steps = {r["step"]: r["c"] for r in conn.execute(
            """SELECT a.step, COUNT(*) AS c FROM audit_log a JOIN incidents i ON i.id=a.incident_id
               WHERE i.tenant_id=? GROUP BY a.step""", (tenant_id,))}
        llm_runs = n("""SELECT COUNT(*) FROM audit_log a JOIN incidents i ON i.id=a.incident_id
                        WHERE i.tenant_id=? AND a.step='analysis_completed' AND a.actor='agent:llm'""", tenant_id)
        events = n("SELECT COUNT(*) FROM events WHERE tenant_id=?", tenant_id)
        duplicates = n("SELECT COUNT(*) FROM audit_log WHERE step='duplicate_event_ignored'")
        paid = n("SELECT COUNT(*) FROM payments WHERE tenant_id=? AND status='succeeded'", tenant_id)
        latest = conn.execute(  # the incident with the most recent activity (audit ids are strictly ordered)
            """SELECT i.id FROM audit_log a JOIN incidents i ON i.id=a.incident_id
               WHERE i.tenant_id=? AND i.type!='CUSTOMER_REPORTED' ORDER BY a.id DESC LIMIT 1""",
            (tenant_id,)).fetchone()
        run_steps = [r["step"] for r in conn.execute(
            "SELECT step FROM audit_log WHERE incident_id=? ORDER BY id", (latest["id"],))] if latest else []

    def ends(state):
        return sum(c for step, c in steps.items() if step.endswith("->" + state))

    counts = {
        "trigger": events, "grace": paid, "check": steps.get("incident_detected", 0),
        "verify": steps.get("analysis_completed", 0) + ends(sm.VERIFICATION_PENDING),
        "ai": steps.get("analysis_completed", 0), "policy": steps.get("policy_decision", 0),
        "human": ends(sm.AWAITING_APPROVAL), "escalate": ends(sm.ESCALATED),
        "refund": steps.get("action_executed", 0), "outcome": ends(sm.RESOLVED),
        "notify": steps.get("customer_query_matched", 0), "dismissed": ends(sm.DISMISSED),
    }
    path = []
    if run_steps:
        path = ["trigger", "grace", "check"]
        has = lambda key: any(key in s for s in run_steps)
        if has("analysis_completed") or has("->verification_pending"):
            path.append("verify")
        for key, node in [("analysis_completed", "ai"), ("policy_decision", "policy"),
                          ("->awaiting_approval", "human"), ("->escalated", "escalate"),
                          ("action_executed", "refund"), ("->resolved", "outcome"),
                          ("->dismissed", "dismissed"), ("customer_query_matched", "notify")]:
            if has(key):
                path.append(node)
    cfg = config.TENANTS[tenant_id]
    return {
        "counts": counts,
        "extra": {"duplicates_ignored": duplicates, "llm_runs": llm_runs,
                  "approved": steps.get("approval_granted", 0),
                  "parked": ends(sm.VERIFICATION_PENDING)},
        "config": {"grace_seconds": cfg["grace_period_seconds"],
                   "escalate_above_amount": cfg["escalate_above_amount"],
                   "min_confidence": cfg["min_confidence"],
                   "approval_required_for": cfg["approval_required_for"],
                   "model": llm.status() if llm.enabled() else None},
        "last_run": {"incident_id": latest["id"] if latest else None, "path": path},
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
    inc["ai_brief"] = insights.incident_brief(inc)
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


@app.get("/favicon.ico", include_in_schema=False)
@app.get("/favicon.svg", include_in_schema=False)
@app.get("/apple-touch-icon.png", include_in_schema=False)
def favicon(request: Request):
    return FileResponse(FRONTEND / request.url.path.lstrip("/"))


@app.get("/prototype/")
def prototype():
    return FileResponse(FRONTEND / "index.html")


@app.get("/prototype/{asset}")
def prototype_asset(asset: str):
    if asset not in {"app.js", "styles.css"}:
        raise HTTPException(404, "asset not found")
    return FileResponse(FRONTEND / asset)
