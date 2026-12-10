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
            "OLLAMA_API_KEY", "ANTHROPIC_API_KEY"]


@pytest.fixture()
def env(monkeypatch):
    for var in LLM_VARS:
        monkeypatch.delenv(var, raising=False)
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
    def __init__(self, content, status=200):
        self.status_code = status
        self._content = content

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


# ---- settings ---------------------------------------------------------------------

def test_disabled_without_key(env):
    s = llm.settings()
    assert s["provider"] == "none" and not s["enabled"]


def test_ollama_key_autodetected(env):
    ollama_on(env)
    s = llm.settings()
    assert s["provider"] == "ollama" and s["enabled"]
    assert s["base_url"] == "https://ollama.com/v1" and s["model"] == "gpt-oss:20b"


def test_model_and_url_overrides(env):
    ollama_on(env)
    env.setenv("SA02_LLM_MODEL", "deepseek-v4.1-flash")
    assert llm.settings()["model"] == "deepseek-v4.1-flash"
    env.setenv("SA02_LLM_PROVIDER", "ollama-local")
    env.setenv("SA02_LLM_MODEL", "llama3.2")
    s = llm.settings()
    assert s["enabled"] and s["base_url"] == "http://localhost:11434/v1"


def test_status_never_exposes_key(env, c):
    ollama_on(env)
    body = c.get("/health").text
    assert "test-key-not-real" not in body
    assert '"provider":"ollama"' in body


def test_request_uses_bearer_and_openai_format(env, monkeypatch):
    ollama_on(env)
    seen = {}

    def fake_post(url, headers, json, timeout):
        seen.update(url=url, auth=headers.get("Authorization"), body=json)
        return FakeResponse("hello")

    monkeypatch.setattr(httpx, "post", fake_post)
    assert llm.chat([{"role": "user", "content": "hi"}], system="s") == "hello"
    assert seen["url"] == "https://ollama.com/v1/chat/completions"
    assert seen["auth"] == "Bearer test-key-not-real"
    assert seen["body"]["messages"][0] == {"role": "system", "content": "s"}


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

    def fake_chat(messages, system, max_tokens=700, json_mode=False):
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
