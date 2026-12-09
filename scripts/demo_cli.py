"""Backup demo: runs the whole story in the terminal against a running server.

Usage:  python scripts/demo_cli.py [--base http://localhost:8000]
"""
import argparse
import json
import time

import httpx

H = {"X-API-Key": "demo-key-123"}


def step(title):
    print(f"\n=== {title} ===")
    time.sleep(0.6)


def main(base: str) -> None:
    c = httpx.Client(base_url=base, headers=H, timeout=10)
    c.post("/demo/reset")

    step("1. Happy path: payment + order")
    c.post("/demo/scenarios/happy_path")
    c.post("/detection/run?fast_forward_seconds=60")
    print("incidents:", len(c.get("/incidents").json()))

    step("2. Silent failure: payment succeeded, order never created")
    print(c.post("/demo/scenarios/silent_failure").json()["results"])

    step("3. Reconciler runs after grace period")
    print(c.post("/detection/run?fast_forward_seconds=60").json())
    inc = c.get("/incidents").json()[0]
    print(f"{inc['id']}  {inc['type']}  state={inc['state']}")
    print("agent:", inc["analysis"]["explanation"])
    print("policy:", inc["policy_decision"])

    step("4. Support lead approves the MOCK refund")
    r = c.post(f"/incidents/{inc['id']}/approve", json={"actor": "support_lead@demo_shop"}).json()
    print("state:", r["state"])
    print("outcome:", json.dumps(r["outcome"], indent=2))

    step("5. Webhook replayed")
    print(c.post("/demo/scenarios/replay_last").json()["results"])
    c.post("/detection/run?fast_forward_seconds=60")
    print("incidents still:", len(c.get("/incidents").json()))

    step("6. Customer asks the support chatbot")
    r = c.post("/support/query", json={"customer_ref": "cust_demo_789",
                                       "message": "My money was deducted, where is my order?"}).json()
    print("bot:", r["reply"])
    print("proactively detected:", r["proactively_detected"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://localhost:8000")
    main(p.parse_args().base)
