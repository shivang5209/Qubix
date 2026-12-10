"""Check the optional AI setup in one command.

Usage (from the repo root, after filling in .env):
    python scripts/check_llm.py            # show settings, send one test message
    python scripts/check_llm.py --models   # also list models your key can use

Never prints the key.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402

from backend.app import config, llm  # noqa: E402,F401  (config loads .env)


def main(list_models: bool) -> int:
    s = llm.settings()
    print(f"provider : {s['provider']}")
    print(f"model    : {s.get('model')}")
    print(f"endpoint : {s.get('base_url')}")
    print(f"key      : {'set' if s.get('api_key') else 'not set'}")
    if not s["enabled"]:
        print(f"\nAI mode is OFF: {s.get('reason') or 'no provider configured'}.")
        print("The app still works with its rules engine. Fill in .env (see .env.example) to turn AI on.")
        return 1

    if list_models and s["provider"] != "anthropic":
        try:
            headers = {"Authorization": f"Bearer {s['api_key']}"} if s.get("api_key") else {}
            if s["provider"].startswith("ollama"):
                r = httpx.get(f"{s['base_url']}/api/tags", headers=headers, timeout=s["timeout"])
                ids = sorted(m.get("name", "?") for m in r.json().get("models", [])) if r.status_code == 200 else []
            else:
                r = httpx.get(f"{s['base_url']}/models", headers=headers, timeout=s["timeout"])
                ids = sorted(m.get("id", "?") for m in r.json().get("data", [])) if r.status_code == 200 else []
            print(f"\nmodels available ({len(ids)}):" if ids else f"\ncould not list models (HTTP {r.status_code})")
            for model_id in ids:
                print("  ", model_id)
        except Exception as exc:
            print(f"\ncould not list models ({type(exc).__name__})")

    print("\nsending a test message…")
    t0 = time.perf_counter()
    try:
        reply = llm.chat([{"role": "user", "content": "Reply with exactly: Qubix AI is connected."}],
                         system="You are a connection test. Follow the instruction exactly.", max_tokens=200)
    except llm.LLMError as exc:
        print(f"FAILED: {exc}")
        print("Check the key, and that the model name exists for your account (try --models).")
        return 2
    print(f"OK in {time.perf_counter() - t0:.1f}s → {reply[:200]}")
    print(f"tokens used by this test: {llm.usage()['total_tokens']}")
    print("\nAI mode is ON. Restart the server; chat replies and incident analysis will use this model.")
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--models", action="store_true")
    sys.exit(main(p.parse_args().models))
