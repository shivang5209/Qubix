"""Optional AI mode: provider settings, grounded chat replies, fallbacks. No network, no real key."""
import os
import tempfile

os.environ.setdefault("SA02_DB", os.path.join(tempfile.mkdtemp(), "test_llm.db"))
os.environ["SA02_DETECTION_INTERVAL"] = "0"
os.environ["SA02_SKIP_DOTENV"] = "1"
os.environ["SA02_LLM_PROVIDER"] = "none"

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import gateway, llm
from backend.app.main import app

H = {"X-API-Key": "demo-key-123"}
LLM_VARS = ["SA02_LLM_PROVIDER", "SA02_LLM_MODEL", "SA02_LLM_BASE_URL", "SA02_LLM_API_KEY",
            "OLLAMA_API_KEY", "ANTHROPIC_API_KEY", "SA02_LLM_DAILY_TOKEN_BUDGET", "SA02_AI_FEATURES"]


@pytest.fixture()
def env(monkeypatch):
    for var in LLM_VARS:
        monkeypatch.delenv(var, raising=False)
    llm._usage.update(calls=0, input_tokens=0, output_tokens=0, by_feature={})
    return monkeypatch


@pytest.fixture()
def c():
    with TestClient(app) as client:
        client.post("/demo/reset", headers=H)
        yield client
        gateway.reset()


def ollama_on(env):
    env.setenv("OLLAMA_API_KEY", "test-key-not-real")


class FakeResponse:
    """Ollama native /api/chat response."""
    def __init__(self, content, status=200, text=""):
        self.status_code = status
        self._content = content
        self.text = text

    def json(self):
        return {"message": {"role": "assistant", "content": self._content}, "prompt_eval_count": 120, "eval_count": 30}


# ---- settings ---------------------------------------------------------------------

def test_disabled_without_key(env):
    s = llm.settings()
    assert s["provider"] == "none" and not s["enabled"]


def test_ollama_key_autodetected(env):
    ollama_on(env)
    s = llm.settings()
    assert s["provider"] == "ollama" and s["enabled"]
    assert s["base_url"] == "https://ollama.com" and s["model"] == "deepseek-v4.1-flash"


def test_model_and_url_overrides(env):
    ollama_on(env)
    env.setenv("SA02_LLM_MODEL", "deepseek-v4.1-flash")
    assert llm.settings()["model"] == "deepseek-v4.1-flash"
    env.setenv("SA02_LLM_PROVIDER", "ollama-local")
    env.setenv("SA02_LLM_MODEL", "llama3.2")
    s = llm.settings()
    assert s["enabled"] and s["base_url"] == "http://localhost:11434"
    env.setenv("SA02_LLM_BASE_URL", "http://localhost:11434/v1")   # an OpenAI-style URL is accepted too
    assert llm.settings()["base_url"] == "http://localhost:11434"


def test_status_never_exposes_key(env, c):
    ollama_on(env)
    body = c.get("/health").text
    assert "test-key-not-real" not in body
    assert '"provider":"ollama"' in body


def test_ollama_native_request_saves_tokens(env, monkeypatch):
    ollama_on(env)
    seen = {}

    def fake_post(url, headers, json, timeout):
        seen.update(url=url, auth=headers.get("Authorization"), body=json)
        return FakeResponse("hello")

    monkeypatch.setattr(httpx, "post", fake_post)
    assert llm.chat([{"role": "user", "content": "hi"}], system="s", max_tokens=150, json_mode=True, feature="chat") == "hello"
    assert seen["url"] == "https://ollama.com/api/chat"
    assert seen["auth"] == "Bearer test-key-not-real"
    assert seen["body"]["model"] == "deepseek-v4.1-flash"
    assert seen["body"]["think"] is False                       # no hidden reasoning tokens
    assert seen["body"]["options"]["num_predict"] == 150        # hard output cap
    assert "format" not in seen["body"] and "response_format" not in seen["body"]  # cloud: no structured output
    assert seen["body"]["messages"][0] == {"role": "system", "content": "s"}
    u = llm.usage()
    assert u["calls"] == 1 and u["total_tokens"] == 150 and u["by_feature"]["chat"]["tokens"] == 150


def test_model_without_thinking_switch_is_retried(env, monkeypatch):
    ollama_on(env)
    bodies = []

    def fake_post(url, headers, json, timeout):
        bodies.append(dict(json))
        return FakeResponse("", 400, '{"error":"model does not support thinking"}') if "think" in json else FakeResponse("ok")

    monkeypatch.setattr(httpx, "post", fake_post)
    assert llm.chat([{"role": "user", "content": "hi"}], system="s") == "ok"
    assert "think" in bodies[0] and "think" not in bodies[1]


def test_daily_budget_turns_ai_off(env, monkeypatch):
    ollama_on(env)
    env.setenv("SA02_LLM_DAILY_TOKEN_BUDGET", "100")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResponse("hi"))
    llm.chat([{"role": "user", "content": "x"}], system="s")         # uses 150 tokens > 100
    assert llm.enabled() is False and llm.status()["budget_reached"] is True
    with pytest.raises(llm.LLMError):
        llm.chat([{"role": "user", "content": "x"}], system="s")


def test_features_can_be_switched_off(env):
    ollama_on(env)
    env.setenv("SA02_AI_FEATURES", "insights")
    assert llm.enabled("insights") and not llm.enabled("chat") and not llm.enabled("analysis")


def test_compact_drops_empty_fields():
    assert llm.compact({"a": 1, "b": None, "c": "", "d": [], "e": {"f": None, "g": 2}}) == '{"a":1,"e":{"g":2}}'


def test_http_error_is_generic(env, monkeypatch):
    ollama_on(env)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResponse("", status=401))
    with pytest.raises(llm.LLMError) as err:
        llm.chat([{"role": "user", "content": "hi"}], system="s")
    assert "test-key" not in str(err.value)


# ---- grounding guard --------------------------------------------------------------

def test_grounding_guard():
    facts = '{"transaction_ref": "txn_abc", "amount": 1499.0, "outcome": {"refund_id": "mock_rfnd_1"}}'
    assert llm.ungrounded_tokens("Your refund mock_rfnd_1 of ₹1,499 is settled.", facts) == []
    assert llm.ungrounded_tokens("Refund mock_rfnd_999 is on the way.", facts) == ["mock_rfnd_999"]
    assert llm.ungrounded_tokens("We refunded 2500 to you.", facts) == ["2500"]
    assert llm.ungrounded_tokens("Expect it in 5-7 working days.", facts) == []


# ---- chat with AI on -------------------------------------------------------------

def _silent_failure_case(c):
    c.post("/demo/scenarios/silent_failure", headers=H)
    c.post("/detection/run?fast_forward_seconds=60", headers=H)


def test_chat_uses_llm_reply_with_facts_and_history(env, c, monkeypatch):
    ollama_on(env)
    _silent_failure_case(c)
    seen = {}

    def fake_chat(messages, system, **kwargs):
        seen["messages"] = messages
        return "We spotted this before you wrote in, and your refund is waiting for approval."

    monkeypatch.setattr(llm, "chat", fake_chat)
    r = c.post("/support/query", headers=H, json={
        "customer_ref": "cust_demo_789", "message": "where is my order?",
        "history": [{"role": "user", "content": "hello"}, {"role": "assistant", "content": "Hi! How can I help?"}],
    }).json()
    assert r["engine"] == "llm" and r["fallback_used"] is False
    assert r["reply"].startswith("We spotted this")
    assert r["case_state"] == "awaiting_approval"          # rules still decide the case
    assert seen["messages"][0]["content"] == "hello"        # history passed through
    assert "awaiting_approval" in seen["messages"][-1]["content"]  # facts passed through


def test_chat_blocks_invented_refund_id(env, c, monkeypatch):
    ollama_on(env)
    _silent_failure_case(c)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: "Refund mock_rfnd_FAKE123 has been sent!")
    r = c.post("/support/query", headers=H, json={"customer_ref": "cust_demo_789",
                                                  "message": "where is my order?"}).json()
    assert r["engine"] == "rules" and r["fallback_used"] is True
    assert "FAKE" not in r["reply"]


def test_chat_falls_back_when_provider_down(env, c, monkeypatch):
    ollama_on(env)

    def boom(*a, **k):
        raise llm.LLMError("provider call failed (ConnectError)")

    monkeypatch.setattr(llm, "chat", boom)
    r = c.post("/support/query", headers=H, json={"customer_ref": "cust_x", "message": "hi"}).json()
    assert r["engine"] == "rules" and r["fallback_used"] is True and r["reply"]


def test_llm_cannot_trigger_actions(env, c, monkeypatch):
    """Even if the model says it refunded, no refund happens and the case state is unchanged."""
    ollama_on(env)
    _silent_failure_case(c)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: "Done, I have refunded you.")
    c.post("/support/query", headers=H, json={"customer_ref": "cust_demo_789",
                                              "message": "refund me now please"})
    inc = c.get("/incidents", headers=H).json()[0]
    assert inc["state"] == "awaiting_approval" and gateway._refunds == {}


def test_agent_analysis_uses_llm_json(env, c, monkeypatch):
    ollama_on(env)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: 'Sure: {"explanation": "Paid, no order.", '
                                                       '"recommended_action": "mock_refund", "confidence": 0.92}')
    _silent_failure_case(c)
    inc = c.get("/incidents", headers=H).json()[0]
    assert inc["analysis"]["engine"] == "llm" and inc["analysis"]["recommended_action"] == "mock_refund"
    assert inc["state"] == "awaiting_approval"              # policy still requires approval
