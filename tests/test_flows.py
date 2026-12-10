"""End-to-end tests for the scripted demo scenarios (docs/TEST_PLAN.md)."""
import os
import tempfile

os.environ["SA02_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["SA02_DETECTION_INTERVAL"] = "0"   # no background loop in tests
os.environ.pop("ANTHROPIC_API_KEY", None)      # deterministic rules engine
os.environ["SA02_SKIP_DOTENV"] = "1"           # never read a developer's .env in tests
os.environ["SA02_LLM_PROVIDER"] = "none"

import pytest
from fastapi.testclient import TestClient

from backend.app import gateway
from backend.app import config
from backend.app.main import app

H = {"X-API-Key": "demo-key-123"}


@pytest.fixture()
def c():
    with TestClient(app) as client:
        client.post("/demo/reset", headers=H)
        yield client
        gateway.reset()


def detect(c, ff=60):
    return c.post(f"/detection/run?fast_forward_seconds={ff}", headers=H).json()


def incidents(c):
    return c.get("/incidents", headers=H).json()


def test_storefront_checkout_support_and_review(c, monkeypatch):
    assert c.get("/storefront/product").status_code == 404
    monkeypatch.setattr(config, "STOREFRONT_DEMO_ENABLED", True)
    monkeypatch.setattr(config, "STOREFRONT_ADMIN_KEY", "test-admin")
    sku = {"sku": "demo-headphones"}
    normal = c.post("/storefront/checkouts", json=sku).json()
    scenario = {"scenario": "order_write_skipped"}
    assert c.put("/storefront/scenario", json=scenario, headers=H).status_code == 403
    admin = {"X-Demo-Admin-Key": "test-admin"}
    assert c.put("/storefront/scenario", json=scenario, headers=admin).status_code == 200
    assert c.post("/storefront/checkouts", json={**sku, "amount_paise": 1}).status_code == 422
    skipped = c.post("/storefront/checkouts", json=sku).json()
    normal_auth = {"Authorization": f"Bearer {normal['checkout_token']}"}
    skipped_auth = {"Authorization": f"Bearer {skipped['checkout_token']}"}
    normal_url = f"/storefront/checkouts/{normal['checkout_id']}"
    skipped_url = f"/storefront/checkouts/{skipped['checkout_id']}"
    assert c.get(normal_url, headers=normal_auth).json()["order_status"] == "confirmed"
    assert c.get(skipped_url, headers=skipped_auth).json()["order_status"] == "pending"
    assert c.get(skipped_url, headers=normal_auth).status_code == 404
    assert c.post(f"{skipped_url}/support", headers=normal_auth, json={"message": "Where is my order?"}).status_code == 404
    assert c.get("/workspace").status_code == 401
    detect(c)
    queue = c.get("/incidents", headers=H, params={"q": skipped["checkout_id"]}).json()
    assert len(queue) == len(incidents(c)) == 1
    detail_url = f"/incidents/{queue[0]['id']}"
    detail = c.get(detail_url, headers=H).json()
    assert "approve" in detail["allowed_operations"]
    metrics = c.get("/workspace", headers=H).json()["metrics"]
    assert metrics["open"] == metrics["needs_review"] == 1
    assert c.post(f"{detail_url}/approve", json={"proposal_version": detail["proposal_version"] + 1},
                  headers=H).status_code == 409
    approval = {"proposal_version": detail["proposal_version"]}
    assert c.post(f"{detail_url}/approve", json=approval, headers=H).json()["state"] == "resolved"
    assert c.post(f"{detail_url}/approve", json=approval, headers=H).status_code == 409
    assert len(c.get(detail_url, headers=H).json()["action_history"]) == 1
    reply = c.post(f"{skipped_url}/support", headers=skipped_auth, json={"message": "What happened to my payment?"}).json()
    assert reply["case_state"] == "resolved"
    assert reply["reply"] == "A mock refund was recorded. No money moved."


def test_production_rejects_legacy_fault_controls(c, monkeypatch):
    monkeypatch.setattr(config, "APP_ENV", "production")
    assert c.post("/demo/scenarios/silent_failure", headers=H).status_code == 404
    assert c.post("/detection/run", headers=H).status_code == 404


def test_auth_required(c):
    assert c.get("/incidents").status_code == 401
    assert c.get("/incidents", headers={"X-API-Key": "wrong"}).status_code == 401


def test_extra_sensitive_fields_rejected(c):
    evt = {"event_id": "e1", "event_type": "payment.succeeded", "occurred_at": "2026-12-09T13:00:00Z",
           "tenant_id": "demo_shop", "card_number": "4111111111111111"}
    assert c.post("/events", json=evt, headers=H).status_code == 422


def test_happy_path_no_incident(c):
    c.post("/demo/scenarios/happy_path", headers=H)
    detect(c)
    assert incidents(c) == []


def test_grace_period_respected(c):
    c.post("/demo/scenarios/silent_failure", headers=H)
    assert detect(c, ff=0)["opened"] == []          # still inside grace period
    assert len(detect(c, ff=60)["opened"]) == 1


def test_silent_failure_approve_refund_resolves(c):
    c.post("/demo/scenarios/silent_failure", headers=H)
    detect(c)
    [inc] = incidents(c)
    assert inc["type"] == "ORDER_NOT_CREATED_AFTER_PAYMENT"
    assert inc["state"] == "awaiting_approval"
    assert inc["analysis"]["recommended_action"] == "mock_refund"
    assert inc["evidence"]["provider_verified_status"] == "succeeded"

    r = c.post(f"/incidents/{inc['id']}/approve", json={"actor": "lead"}, headers=H).json()
    assert r["state"] == "resolved"
    assert r["outcome"]["mocked"] is True and r["outcome"]["result"] == "refund_settled"

    # Approving again must not refund twice.
    again = c.post(f"/incidents/{inc['id']}/approve", json={"actor": "lead"}, headers=H)
    assert again.status_code == 409


def test_retry_success_no_false_incident(c):
    c.post("/demo/scenarios/retry_success", headers=H)
    detect(c)
    assert incidents(c) == []


def test_duplicate_webhook_ignored(c):
    c.post("/demo/scenarios/silent_failure", headers=H)
    replay = c.post("/demo/scenarios/replay_last", headers=H).json()
    assert all(r["status"] == "duplicate_ignored" for r in replay["results"])
    detect(c)
    detect(c)
    assert len(incidents(c)) == 1


def test_duplicate_payment_detected(c):
    c.post("/demo/scenarios/duplicate_payment", headers=H)
    detect(c)
    [inc] = incidents(c)
    assert inc["type"] == "DUPLICATE_PAYMENT"
    assert inc["transaction_ref"].startswith("txn_dupB")   # the second charge, not the fulfilled one


def test_high_value_escalates(c):
    c.post("/demo/scenarios/high_value_failure", headers=H)
    detect(c)
    [inc] = incidents(c)
    assert inc["state"] == "escalated"
    assert any("escalation limit" in r for r in inc["policy_decision"]["reasons"])


def test_gateway_down_parks_then_recovers(c):
    c.post("/demo/scenarios/silent_failure", headers=H)
    c.post("/demo/gateway?reachable=false", headers=H)
    detect(c)
    [inc] = incidents(c)
    assert inc["state"] == "verification_pending"
    c.post("/demo/gateway?reachable=true", headers=H)
    detect(c)
    assert incidents(c)[0]["state"] == "awaiting_approval"


def test_order_appears_before_approval_dismisses(c):
    res = c.post("/demo/scenarios/silent_failure", headers=H).json()
    txn = res["results"][0]["transaction_ref"]
    detect(c)
    [inc] = incidents(c)
    late_order = {"event_id": "evt_late", "event_type": "order.created", "occurred_at": "2026-12-09T13:05:00Z",
                  "tenant_id": "demo_shop", "transaction_ref": txn, "order_ref": inc["order_ref"]}
    c.post("/events", json=late_order, headers=H)
    r = c.post(f"/incidents/{inc['id']}/approve", json={"actor": "lead"}, headers=H).json()
    assert r["state"] == "dismissed"


def test_customer_query_finds_proactive_case(c):
    c.post("/demo/scenarios/silent_failure", headers=H)
    detect(c)
    r = c.post("/support/query", json={"customer_ref": "cust_demo_789",
                                       "message": "My money was deducted, where is my order?"}, headers=H).json()
    assert r["case_id"] and r["proactively_detected"] is True
    assert "approval" in r["reply"]


def test_customer_query_without_signal_opens_case(c):
    r = c.post("/support/query", json={"customer_ref": "cust_new",
                                       "message": "I was charged but never got my order"}, headers=H).json()
    assert r["case_state"] == "escalated" and r["proactively_detected"] is False


@pytest.mark.parametrize("changes", [
    {"occurred_at": "not-a-date"},
    {"occurred_at": "2026-12-09T13:00:00"},
    {"transaction_ref": None},
    {"transaction_ref": " "},
    {"amount": None},
    {"event_id": " "},
    {"event_type": "order.created", "order_ref": None},
])
def test_malformed_events_rejected_before_storage(c, changes):
    from backend.app.db import connect

    event = {"event_id": "evt_invalid", "event_type": "payment.succeeded",
             "occurred_at": "2026-12-09T13:00:00Z", "tenant_id": "demo_shop",
             "transaction_ref": "txn_invalid", "order_ref": "order_invalid", "amount": 100}
    event.update(changes)
    assert c.post("/events", json=event, headers=H).status_code == 422
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0
    assert detect(c)["opened"] == []


def test_unsupported_action_never_runs_refund(c):
    import json
    from backend.app.db import connect

    c.post("/demo/scenarios/silent_failure", headers=H)
    detect(c)
    [inc] = incidents(c)
    with connect() as conn:
        conn.execute("UPDATE incidents SET policy_decision=? WHERE id=?",
                     (json.dumps({"decision": "require_approval", "action": "mock_recreate_order"}), inc["id"]))
    response = c.post(f"/incidents/{inc['id']}/approve", json={"actor": "lead"}, headers=H)
    assert response.status_code == 409
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM actions").fetchone()[0] == 0


def test_duplicate_refund_message_matches_incident(c):
    c.post("/demo/scenarios/duplicate_payment", headers=H)
    detect(c)
    [inc] = incidents(c)
    response = c.post(f"/incidents/{inc['id']}/approve", json={"actor": "lead"}, headers=H)
    assert response.status_code == 200
    result = response.json()
    assert result["state"] == "resolved"
    message = result["outcome"]["customer_message"]
    assert "duplicate charge" in message
    assert "No real money has moved" in message


def test_human_request_escalates_existing_case_once(c):
    c.post("/demo/scenarios/silent_failure", headers=H)
    detect(c)
    [inc] = incidents(c)
    for _ in range(2):
        response = c.post("/support/query", headers=H, json={
            "customer_ref": "cust_demo_789", "message": "Please let me talk to a human"})
        assert response.status_code == 200
        result = response.json()
        assert result["case_id"] == inc["id"]
        assert result["case_state"] == "escalated"
    assert len(incidents(c)) == 1
    detail = c.get(f"/incidents/{inc['id']}", headers=H).json()
    assert any(entry["step"] == "human_requested" for entry in detail["audit_log"])
    assert c.post(f"/incidents/{inc['id']}/approve", headers=H,
                  json={"actor": "lead"}).status_code == 409


def test_human_request_after_resolution_opens_new_handoff(c):
    c.post("/demo/scenarios/silent_failure", headers=H)
    detect(c)
    [inc] = incidents(c)
    c.post(f"/incidents/{inc['id']}/approve", headers=H, json={"actor": "lead"})
    result = c.post("/support/query", headers=H, json={
        "customer_ref": "cust_demo_789", "message": "I need a human"}).json()
    assert result["case_state"] == "escalated"
    assert result["case_id"] != inc["id"]
    assert c.get(f"/incidents/{inc['id']}", headers=H).json()["state"] == "resolved"


def test_llm_failure_is_visible_without_leaking_error(c, monkeypatch):
    from backend.app import agent, llm
    monkeypatch.setattr(llm, "enabled", lambda *a, **k: True)  # AI mode on, without a real key
    def fail(*args):
        raise RuntimeError("private-provider-error")
    monkeypatch.setattr(agent, "_llm", fail)
    c.post("/demo/scenarios/silent_failure", headers=H)
    detect(c)
    [inc] = incidents(c)
    analysis = inc["analysis"]
    assert analysis["engine"] == "rules"
    assert analysis["fallback_used"] is True
    assert analysis["fallback_reason"]
    assert "private-provider-error" not in str(analysis)
    health = c.get("/health").json()
    assert health["configured_agent_engine"] == "llm"
    assert "agent_engine" not in health


def test_successful_llm_analysis_reports_actual_engine(c, monkeypatch):
    from backend.app import agent, llm
    monkeypatch.setattr(llm, "enabled", lambda *a, **k: True)  # AI mode on, without a real key
    monkeypatch.setattr(agent, "_llm", lambda *args: {
        "explanation": "A policy-grounded explanation.",
        "recommended_action": "mock_refund", "confidence": 0.8, "engine": "llm"})
    c.post("/demo/scenarios/silent_failure", headers=H)
    detect(c)
    [inc] = incidents(c)
    assert inc["analysis"]["engine"] == "llm"
    assert inc["analysis"]["fallback_used"] is False


def test_rules_mode_is_not_reported_as_fallback(c):
    c.post("/demo/scenarios/silent_failure", headers=H)
    detect(c)
    [inc] = incidents(c)
    assert inc["analysis"]["engine"] == "rules"
    assert inc["analysis"]["fallback_used"] is False


def test_policy_question_answers_without_opening_a_case(c):
    r = c.post("/support/query", headers=H, json={"customer_ref": "cust_faq",
                                                  "message": "What is your refund policy?"}).json()
    assert r["intent"] == "faq" and r["case_id"] is None
    assert "refund" in r["reply"].lower()
    assert incidents(c) == []


def test_greeting_gets_a_friendly_reply(c):
    r = c.post("/support/query", headers=H, json={"customer_ref": "cust_hi", "message": "hi"}).json()
    assert r["intent"] == "greeting" and r["case_id"] is None
    assert "Qubix Assistant" in r["reply"]


def test_resolved_reply_formats_money_once(c):
    c.post("/demo/scenarios/silent_failure", headers=H)
    detect(c)
    [inc] = incidents(c)
    c.post(f"/incidents/{inc['id']}/approve", json={"actor": "lead"}, headers=H)
    r = c.post("/support/query", headers=H, json={"customer_ref": "cust_demo_789",
                                                  "message": "where is my order?"}).json()
    assert "₹1,499.00" in r["reply"] and "1499.0" not in r["reply"]
    assert r["reply"].count(inc["transaction_ref"]) == 1


def test_workflow_counts_and_last_run_path(c):
    c.post("/demo/scenarios/silent_failure", headers=H)
    c.post("/demo/scenarios/high_value_failure", headers=H)
    detect(c)
    waiting = [i for i in incidents(c) if i["state"] == "awaiting_approval"][0]
    c.post(f"/incidents/{waiting['id']}/approve", json={"actor": "lead"}, headers=H)
    w = c.get("/workflow", headers=H).json()
    assert w["counts"]["check"] == 2 and w["counts"]["escalate"] == 1
    assert w["counts"]["refund"] == 1 and w["counts"]["outcome"] == 1
    assert w["config"]["grace_seconds"] > 0
    assert w["last_run"]["incident_id"] == waiting["id"]
    assert w["last_run"]["path"][-3:] == ["human", "refund", "outcome"]
    assert c.get("/workflow").status_code == 401


def test_audit_analytics_reports_tenant_outcomes_and_csv(c):
    import csv
    from datetime import datetime, timedelta, timezone
    from io import StringIO
    from backend.app.db import audit, connect

    today = datetime.now(timezone.utc).date()
    yesterday = today - timedelta(days=1)
    c.post("/demo/scenarios/silent_failure", headers=H)
    detect(c)
    [incident] = incidents(c)
    inc_id = incident["id"]
    with connect() as conn:
        conn.execute("UPDATE incidents SET created_at=? WHERE id=?",
                     (f"{yesterday}T23:59:00+00:00", inc_id))
        audit(conn, inc_id, "operator", "approval_granted")
        audit(conn, None, "ingest", "duplicate_event_ignored", tenant_id="demo_shop")
        audit(conn, None, "ingest", "duplicate_event_ignored", tenant_id="another_tenant")
        audit(conn, None, "legacy", "duplicate_event_ignored")
        conn.execute("UPDATE audit_log SET ts=? WHERE incident_id=? AND step='incident_detected'",
                     (f"{yesterday}T23:59:00Z", inc_id))
        conn.execute("UPDATE audit_log SET ts=? WHERE tenant_id=? AND incident_id IS NULL",
                     (f"{today}T01:00:00+01:00", "demo_shop"))
    params = {"start": today.isoformat(), "end": today.isoformat()}
    assert c.get("/analytics", params=params).status_code == 401
    assert c.get("/analytics/export.csv", params=params).status_code == 401
    before = c.get("/analytics", headers=H, params=params).json()["totals"]
    assert before["detected"] == before["verified_mock_refunds"] == 0
    assert before["resolved"] == 0
    assert before["median_resolution_seconds"] is None

    details = c.get(f"/incidents/{inc_id}", headers=H).json()
    response = c.post(f"/incidents/{inc_id}/approve", headers=H, json={
        "actor": "operator", "proposal_version": details["proposal_version"]})
    assert response.status_code == 200
    with connect() as conn:
        audit(conn, inc_id, "verifier", "state:action_executed->resolved", {"refund_id": "repeat"})
        expected_events = conn.execute("""
            SELECT COUNT(*) FROM audit_log WHERE tenant_id='demo_shop' AND date(ts)=?
        """, (today.isoformat(),)).fetchone()[0]
    response = c.get("/analytics", headers=H, params=params)
    assert response.status_code == 200
    report = response.json()
    assert report["timezone"] == "UTC"
    assert report["totals"]["audit_events"] == expected_events
    assert report["totals"]["resolved"] == report["totals"]["verified_mock_refunds"] == 1
    assert report["totals"]["resolution_samples"] == 1
    assert report["totals"]["median_resolution_seconds"] >= 60
    assert inc_id not in response.text
    exported = c.get("/analytics/export.csv", headers=H, params=params)
    total, day = list(csv.DictReader(StringIO(exported.text)))
    assert total["period"] == "total" and day["period"] == "day"
    assert int(total["audit_events"]) == report["totals"]["audit_events"]
    assert int(day["verified_mock_refunds"]) == 1
    assert inc_id not in exported.text


def test_audit_analytics_empty_and_invalid_dates(c):
    response = c.get("/analytics", headers=H)
    report = response.json()
    assert response.status_code == 200
    assert len(report["daily"]) == 30
    assert report["totals"]["audit_events"] == 0
    assert report["totals"]["median_resolution_seconds"] is None
    for start, end in [("2025-01-01", "2025-06-01"), ("2025-01-02", "2025-01-01"),
                       ("invalid", "2025-01-01")]:
        assert c.get("/analytics", headers=H, params={"start": start, "end": end}).status_code == 422


def test_audit_tenant_migration_is_idempotent(tmp_path, monkeypatch):
    import sqlite3
    from backend.app.db import connect, init_db

    path = tmp_path / "legacy.sqlite"
    monkeypatch.setattr(config, "DB_PATH", str(path))
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id TEXT,
                actor TEXT NOT NULL, step TEXT NOT NULL, detail TEXT, ts TEXT NOT NULL);
            INSERT INTO audit_log (incident_id, actor, step, ts) VALUES
                ('old', 'detector', 'incident_detected', '2026-01-01T00:00:00Z'),
                (NULL, 'ingest', 'duplicate_event_ignored', '2026-01-01T00:00:00Z');
        """)
    init_db()
    with connect() as conn:
        conn.execute("""
            INSERT INTO incidents (id, tenant_id, type, severity, state, created_at, updated_at)
            VALUES ('old', 'demo_shop', 'CUSTOMER_REPORTED', 'low', 'detected', '2026-01-01', '2026-01-01')
        """)
    init_db()
    init_db()
    with connect() as conn:
        assert [row["tenant_id"] for row in conn.execute(
            "SELECT tenant_id FROM audit_log ORDER BY id")] == ["demo_shop", None]
