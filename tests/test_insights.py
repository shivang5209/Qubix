"""AI insights: 2-line summary + tips, rules fallback, AI grounding and caching. No network."""
import os
import tempfile

os.environ.setdefault("SA02_DB", os.path.join(tempfile.mkdtemp(), "test_insights.db"))
os.environ["SA02_DETECTION_INTERVAL"] = "0"
os.environ["SA02_SKIP_DOTENV"] = "1"
os.environ["SA02_LLM_PROVIDER"] = "none"

import pytest
from fastapi.testclient import TestClient

from backend.app import gateway, insights, llm
from backend.app.main import app

H = {"X-API-Key": "demo-key-123"}


@pytest.fixture()
def c(monkeypatch):
    for var in ["SA02_LLM_PROVIDER", "OLLAMA_API_KEY", "SA02_LLM_API_KEY", "ANTHROPIC_API_KEY"]:
        monkeypatch.delenv(var, raising=False)
    insights._cache.clear()
    with TestClient(app) as client:
        client.post("/demo/reset", headers=H)
        yield client
        gateway.reset()


def make_two_failures(c):
    c.post("/demo/scenarios/silent_failure", headers=H)
    c.post("/demo/scenarios/silent_failure", headers=H)
    c.post("/detection/run?fast_forward_seconds=60", headers=H)
    return c.get("/incidents", headers=H).json()


def test_empty_workspace_says_all_clear(c):
    brief = c.get("/workspace", headers=H).json()["insights"]
    assert brief["engine"] == "rules" and len(brief["summary"]) == 2
    assert "Nothing needs attention" in brief["summary"][1]


def test_workspace_brief_counts_money_and_points_to_oldest(c):
    rows = make_two_failures(c)
    brief = c.get("/workspace", headers=H).json()["insights"]
    assert "2 open incident(s)" in brief["summary"][0] and "₹2,998.00" in brief["summary"][0]
    assert any(r["id"] in brief["tips"][0] for r in rows)
    assert any("order service" in t for t in brief["tips"])


def test_incident_brief_has_two_lines_and_tips(c):
    inc = make_two_failures(c)[0]
    brief = c.get(f"/incidents/{inc['id']}", headers=H).json()["ai_brief"]
    assert len(brief["summary"]) == 2 and brief["engine"] == "rules"
    assert inc["transaction_ref"] in brief["summary"][0]
    assert "approve" in brief["summary"][1]
    assert any("1 similar incident" in t for t in brief["tips"])


def test_ai_brief_used_when_grounded(c, monkeypatch):
    inc = make_two_failures(c)[0]
    monkeypatch.setattr(llm, "enabled", lambda *a, **k: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: '{"summary": ["Paid but no order.", "Approve the refund."], "tips": ["Check the order DB."]}')
    brief = c.get(f"/incidents/{inc['id']}", headers=H).json()["ai_brief"]
    assert brief["engine"] == "llm" and brief["summary"] == ["Paid but no order.", "Approve the refund."]


def test_ai_brief_with_invented_amount_falls_back(c, monkeypatch):
    inc = make_two_failures(c)[0]
    monkeypatch.setattr(llm, "enabled", lambda *a, **k: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: '{"summary": ["Refund ₹9,999 now.", "Done."], "tips": []}')
    brief = c.get(f"/incidents/{inc['id']}", headers=H).json()["ai_brief"]
    assert brief["engine"] == "rules" and brief["fallback_used"] is True


def test_brief_is_cached_until_data_changes(c, monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "enabled", lambda *a, **k: True)
    def fake(messages, system, **k):
        if "operations analyst" in system:     # count insight calls only (incident analysis also uses the AI)
            calls.append(1)
        return '{"summary": ["A.", "B."], "tips": []}'
    monkeypatch.setattr(llm, "chat", fake)
    make_two_failures(c)
    for _ in range(3):
        c.get("/workspace", headers=H)
    assert len(calls) == 1                      # polling does not re-call the AI
    c.post("/demo/scenarios/high_value_failure", headers=H)
    c.post("/detection/run?fast_forward_seconds=60", headers=H)
    c.get("/workspace", headers=H)
    assert len(calls) >= 2                      # new data, new brief
