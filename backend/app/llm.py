"""Optional LLM client. OFF unless a key (or a local Ollama) is configured.

Providers (set SA02_LLM_PROVIDER, or let it auto-detect from which key is present):

  ollama             Ollama Cloud, https://ollama.com/v1, key: OLLAMA_API_KEY          (default model gpt-oss:20b)
  ollama-local       Local Ollama, http://localhost:11434/v1, no key needed            (set SA02_LLM_MODEL)
  openai-compatible  Any OpenAI-style /chat/completions API: set SA02_LLM_BASE_URL,
                     SA02_LLM_API_KEY and SA02_LLM_MODEL (OpenAI, DeepSeek, Groq, ...)
  anthropic          Anthropic Messages API, key: ANTHROPIC_API_KEY
  none               Disabled: the app uses its deterministic rules engine

Overrides for any provider: SA02_LLM_MODEL, SA02_LLM_BASE_URL, SA02_LLM_API_KEY, SA02_LLM_TIMEOUT.

Settings are read at call time, so a key added to .env works after a server restart.
The key never leaves the backend: it is not returned by any endpoint or sent to the browser.
"""
import json
import os
import re
from urllib.parse import urlparse

import httpx

PROVIDERS = {
    #  name               default base URL                   key env var          default model
    "ollama":            ("https://ollama.com/v1",           "OLLAMA_API_KEY",    "gpt-oss:20b"),
    "ollama-local":      ("http://localhost:11434/v1",       None,                None),
    "openai-compatible": (None,                              "SA02_LLM_API_KEY",  None),
    "anthropic":         ("https://api.anthropic.com/v1",    "ANTHROPIC_API_KEY", "claude-haiku-5-5"),
}


class LLMError(Exception):
    """Any provider failure. Messages are generic: never include keys or provider responses."""


def settings() -> dict:
    env = os.environ
    provider = env.get("SA02_LLM_PROVIDER", "").strip().lower()
    if not provider:
        if env.get("OLLAMA_API_KEY"):
            provider = "ollama"
        elif env.get("SA02_LLM_API_KEY") and env.get("SA02_LLM_BASE_URL"):
            provider = "openai-compatible"
        elif env.get("ANTHROPIC_API_KEY"):
            provider = "anthropic"
        else:
            provider = "none"
    if provider == "none":
        return {"provider": "none", "enabled": False, "reason": "no AI key configured"}
    if provider not in PROVIDERS:
        return {"provider": "none", "enabled": False, "reason": f"unknown provider '{provider}'"}

    base_default, key_var, model_default = PROVIDERS[provider]
    base_url = (env.get("SA02_LLM_BASE_URL") or base_default or "").rstrip("/")
    api_key = env.get("SA02_LLM_API_KEY") or (env.get(key_var) if key_var else None)
    model = env.get("SA02_LLM_MODEL") or model_default
    reason = None
    if not base_url:
        reason = "SA02_LLM_BASE_URL is not set"
    elif provider != "ollama-local" and not api_key:
        reason = f"{key_var} is not set"
    elif not model:
        reason = "SA02_LLM_MODEL is not set"
    return {"provider": provider, "base_url": base_url, "api_key": api_key, "model": model,
            "timeout": float(env.get("SA02_LLM_TIMEOUT", "25")), "enabled": reason is None, "reason": reason}


def enabled() -> bool:
    return settings()["enabled"]


def status() -> dict:
    """Safe to expose: no key, only the host of the base URL."""
    s = settings()
    return {"enabled": s["enabled"], "provider": s["provider"], "model": s.get("model"),
            "host": urlparse(s.get("base_url") or "").netloc or None,
            "reason": s.get("reason")}


def chat(messages: list[dict], system: str, max_tokens: int = 700, json_mode: bool = False,
         timeout: float | None = None) -> str:
    s = settings()
    if timeout:
        s["timeout"] = min(s["timeout"], timeout)
    if not s["enabled"]:
        raise LLMError("LLM is not configured")
    try:
        if s["provider"] == "anthropic":
            return _anthropic(s, messages, system, max_tokens)
        return _openai_compatible(s, messages, system, max_tokens, json_mode)
    except LLMError:
        raise
    except Exception as exc:  # network, HTTP, parsing
        raise LLMError(f"provider call failed ({type(exc).__name__})") from None


def _openai_compatible(s: dict, messages: list[dict], system: str, max_tokens: int, json_mode: bool) -> str:
    headers = {"Content-Type": "application/json"}
    if s["api_key"]:
        headers["Authorization"] = f"Bearer {s['api_key']}"
    body = {"model": s["model"], "messages": [{"role": "system", "content": system}, *messages],
            "max_tokens": max_tokens, "temperature": 0.2, "stream": False}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    r = httpx.post(f"{s['base_url']}/chat/completions", headers=headers, json=body, timeout=s["timeout"])
    if r.status_code != 200:
        raise LLMError(f"provider returned HTTP {r.status_code}")
    content = (r.json()["choices"][0]["message"].get("content") or "").strip()
    if not content:
        raise LLMError("provider returned an empty reply")
    return content


def _anthropic(s: dict, messages: list[dict], system: str, max_tokens: int) -> str:
    headers = {"x-api-key": s["api_key"], "anthropic-version": "2023-06-01", "Content-Type": "application/json"}
    body = {"model": s["model"], "max_tokens": max_tokens, "system": system, "messages": messages}
    r = httpx.post(f"{s['base_url']}/messages", headers=headers, json=body, timeout=s["timeout"])
    if r.status_code != 200:
        raise LLMError(f"provider returned HTTP {r.status_code}")
    parts = [b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text"]
    content = "".join(parts).strip()
    if not content:
        raise LLMError("provider returned an empty reply")
    return content


def extract_json(text: str) -> dict:
    """Models sometimes wrap JSON in prose or code fences; take the outermost object."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("reply was not JSON")
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        raise LLMError("reply was not valid JSON") from None


_REF = re.compile(r"\b(?:mock_rfnd|inc|txn|order|cust)_[A-Za-z0-9_]+\b")
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def ungrounded_tokens(reply: str, facts: str) -> list[str]:
    """References or 3+ digit numbers in the reply that do not appear in the facts.

    Catches the most harmful hallucinations: invented refund IDs, order numbers and amounts.
    """
    facts_norm = facts.replace(",", "")
    bad = [ref for ref in _REF.findall(reply) if ref not in facts]
    for num in _NUM.findall(_REF.sub(" ", reply)):  # references were checked above
        plain = num.replace(",", "").rstrip(".")
        digits = plain.split(".")[0]
        if len(digits) >= 3 and plain not in facts_norm and digits not in facts_norm:
            bad.append(num)
    return bad
