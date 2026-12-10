"""Optional LLM client. OFF unless a key (or a local Ollama) is configured.

Providers (set SA02_LLM_PROVIDER, or let it auto-detect from which key is present):

  ollama             Ollama Cloud, https://ollama.com, key: OLLAMA_API_KEY   (default model deepseek-v4.1-flash)
  ollama-local       Local Ollama, http://localhost:11434, no key needed      (set SA02_LLM_MODEL)
  openai-compatible  Any OpenAI-style /chat/completions API: set SA02_LLM_BASE_URL,
                     SA02_LLM_API_KEY and SA02_LLM_MODEL (OpenAI, DeepSeek, Groq, ...)
  anthropic          Anthropic Messages API, key: ANTHROPIC_API_KEY
  none               Disabled: the app uses its deterministic rules engine

Overrides for any provider: SA02_LLM_MODEL, SA02_LLM_BASE_URL, SA02_LLM_API_KEY, SA02_LLM_TIMEOUT.

Token saving:
  Ollama uses its native /api/chat with thinking turned off (no hidden reasoning tokens) and a
  per-call output cap. SA02_LLM_DAILY_TOKEN_BUDGET (default 200000) turns AI off for the rest of the
  day once reached; SA02_AI_FEATURES (default "insights,chat,analysis") picks which features use AI.
  Every call's tokens are counted per feature (usage()).

Settings are read at call time, so a key added to .env works after a server restart.
The key never leaves the backend: it is not returned by any endpoint or sent to the browser.
"""
import json
import os
import re
import threading
from datetime import date
from urllib.parse import urlparse

import httpx

PROVIDERS = {
    #  name               default base URL                   key env var          default model
    "ollama":            ("https://ollama.com",              "OLLAMA_API_KEY",    "deepseek-v4.1-flash"),
    "ollama-local":      ("http://localhost:11434",          None,                None),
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
    if provider.startswith("ollama") and base_url.endswith("/v1"):
        base_url = base_url[:-3]  # Ollama's native API lives at the root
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


# ---- Token meter and daily budget ----------------------------------------------------------
_lock = threading.Lock()
_usage = {"day": date.today().isoformat(), "calls": 0, "input_tokens": 0, "output_tokens": 0, "by_feature": {}}


def _budget() -> int:
    try:
        return max(0, int(os.environ.get("SA02_LLM_DAILY_TOKEN_BUDGET", "200000")))
    except ValueError:
        return 200000


def _features() -> set[str]:
    return {f.strip() for f in os.environ.get("SA02_AI_FEATURES", "insights,chat,analysis").split(",") if f.strip()}


def _roll_day() -> None:
    today = date.today().isoformat()
    if _usage["day"] != today:
        _usage.update(day=today, calls=0, input_tokens=0, output_tokens=0, by_feature={})


def _record(feature: str, tokens_in: int, tokens_out: int) -> None:
    with _lock:
        _roll_day()
        _usage["calls"] += 1
        _usage["input_tokens"] += tokens_in
        _usage["output_tokens"] += tokens_out
        f = _usage["by_feature"].setdefault(feature, {"calls": 0, "tokens": 0})
        f["calls"] += 1
        f["tokens"] += tokens_in + tokens_out


def usage() -> dict:
    with _lock:
        _roll_day()
        used = _usage["input_tokens"] + _usage["output_tokens"]
        return {**json.loads(json.dumps(_usage)), "total_tokens": used, "daily_budget": _budget(),
                "budget_left": max(0, _budget() - used), "features": sorted(_features())}


def over_budget() -> bool:
    return usage()["budget_left"] <= 0


def enabled(feature: str | None = None) -> bool:
    """AI is on, the feature is switched on, and today's token budget is not used up."""
    if not settings()["enabled"]:
        return False
    if feature and feature not in _features():
        return False
    return not over_budget()


def status() -> dict:
    """Safe to expose: no key, only the host of the base URL."""
    s = settings()
    u = usage()
    return {"enabled": s["enabled"], "provider": s["provider"], "model": s.get("model"),
            "host": urlparse(s.get("base_url") or "").netloc or None, "reason": s.get("reason"),
            "usage_today": {k: u[k] for k in ("calls", "total_tokens", "daily_budget", "budget_left", "by_feature")},
            "budget_reached": u["budget_left"] <= 0}


def chat(messages: list[dict], system: str, max_tokens: int = 300, json_mode: bool = False,
         timeout: float | None = None, feature: str = "other") -> str:
    s = settings()
    if timeout:
        s["timeout"] = min(s["timeout"], timeout)
    if not s["enabled"]:
        raise LLMError("LLM is not configured")
    if over_budget():
        raise LLMError("daily AI token budget reached")
    try:
        if s["provider"] == "anthropic":
            text, tin, tout = _anthropic(s, messages, system, max_tokens)
        elif s["provider"].startswith("ollama"):
            text, tin, tout = _ollama(s, messages, system, max_tokens)
        else:
            text, tin, tout = _openai_compatible(s, messages, system, max_tokens, json_mode)
    except LLMError:
        raise
    except Exception as exc:  # network, HTTP, parsing
        raise LLMError(f"provider call failed ({type(exc).__name__})") from None
    _record(feature, tin, tout)
    return text


def _estimate(text: str) -> int:
    return max(1, len(text) // 4)  # rough token count when a provider does not report usage


def _ollama(s: dict, messages: list[dict], system: str, max_tokens: int):
    """Ollama native API: thinking off (no hidden reasoning tokens) and a hard output cap.
    Cloud models do not support structured outputs, so JSON is requested in the prompt only."""
    headers = {"Content-Type": "application/json"}
    if s["api_key"]:
        headers["Authorization"] = f"Bearer {s['api_key']}"
    body = {"model": s["model"], "messages": [{"role": "system", "content": system}, *messages],
            "stream": False, "think": False, "options": {"num_predict": max_tokens, "temperature": 0.2}}
    r = httpx.post(f"{s['base_url']}/api/chat", headers=headers, json=body, timeout=s["timeout"])
    if r.status_code == 400 and "think" in r.text.lower():
        body.pop("think")  # this model has no thinking switch: ask again without it
        r = httpx.post(f"{s['base_url']}/api/chat", headers=headers, json=body, timeout=s["timeout"])
    if r.status_code != 200:
        raise LLMError(f"provider returned HTTP {r.status_code}")
    data = r.json()
    content = ((data.get("message") or {}).get("content") or "").strip()
    if not content:
        raise LLMError("provider returned an empty reply")
    prompt = system + "".join(m["content"] for m in messages)
    return content, data.get("prompt_eval_count") or _estimate(prompt), data.get("eval_count") or _estimate(content)


def _openai_compatible(s: dict, messages: list[dict], system: str, max_tokens: int, json_mode: bool):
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
    data = r.json()
    content = (data["choices"][0]["message"].get("content") or "").strip()
    if not content:
        raise LLMError("provider returned an empty reply")
    u = data.get("usage") or {}
    return content, u.get("prompt_tokens") or _estimate(system + str(messages)), u.get("completion_tokens") or _estimate(content)


def _anthropic(s: dict, messages: list[dict], system: str, max_tokens: int) -> str:
    headers = {"x-api-key": s["api_key"], "anthropic-version": "2023-06-01", "Content-Type": "application/json"}
    body = {"model": s["model"], "max_tokens": max_tokens, "system": system, "messages": messages}
    r = httpx.post(f"{s['base_url']}/messages", headers=headers, json=body, timeout=s["timeout"])
    if r.status_code != 200:
        raise LLMError(f"provider returned HTTP {r.status_code}")
    data = r.json()
    parts = [b.get("text", "") for b in data.get("content", []) if b.get("type") == "text"]
    content = "".join(parts).strip()
    if not content:
        raise LLMError("provider returned an empty reply")
    u = data.get("usage") or {}
    return content, u.get("input_tokens") or _estimate(system + str(messages)), u.get("output_tokens") or _estimate(content)


def compact(value) -> str:
    """Smallest faithful JSON for a prompt: no empty fields, no spaces. Fewer tokens, same facts."""
    def strip(v):
        if isinstance(v, dict):
            return {k: strip(x) for k, x in v.items() if x not in (None, "", [], {})}
        if isinstance(v, list):
            return [strip(x) for x in v]
        return v
    return json.dumps(strip(value), ensure_ascii=False, separators=(",", ":"), default=str)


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
