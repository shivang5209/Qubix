"""Scripted evaluation: runs many synthetic cases through the REAL pipeline and measures it.

Every case has a known expected outcome (ground truth). The script sends events through
POST /events, runs detection, approves refunds, replays webhooks and asks the chatbot,
then compares what happened with what should have happened.

Usage:   python scripts/evaluate.py [--cases 200] [--seed 7] [--out docs/10_EVALUATION_RESULTS.md]

Honest scope: synthetic, scripted cases against mocked payment/order services, run in one
process. These numbers show the logic behaves as designed; they are NOT production accuracy.
"""
import argparse
import os
import random
import statistics
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["SA02_DB"] = os.path.join(tempfile.mkdtemp(), "eval.db")
os.environ["SA02_DETECTION_INTERVAL"] = "0"
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ["SA02_SKIP_DOTENV"] = "1"
os.environ["SA02_LLM_PROVIDER"] = "none"

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import gateway  # noqa: E402
from backend.app.main import app  # noqa: E402

H = {"X-API-Key": "demo-key-123"}
ESCALATE_ABOVE = 5000

# case kind -> (expected incident type or None, expected state after detection)
EXPECTED = {
    "happy": (None, None),
    "retry_then_success": (None, None),
    "late_order_within_grace": (None, None),
    "silent_failure": ("ORDER_NOT_CREATED_AFTER_PAYMENT", "awaiting_approval"),
    "silent_failure_high_value": ("ORDER_NOT_CREATED_AFTER_PAYMENT", "escalated"),
    "duplicate_payment": ("DUPLICATE_PAYMENT", "awaiting_approval"),
    "order_arrives_before_approval": ("ORDER_NOT_CREATED_AFTER_PAYMENT", "awaiting_approval"),
}
LABEL = {
    "happy": "Payment + order (normal)",
    "retry_then_success": "Payment fails, retry succeeds",
    "late_order_within_grace": "Order arrives late but inside grace period",
    "silent_failure": "Paid, order never created",
    "silent_failure_high_value": "Paid > INR 5000, order never created",
    "duplicate_payment": "Same order charged twice",
    "order_arrives_before_approval": "Order appears after detection, before approval",
}


def ts() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Runner:
    def __init__(self, client: TestClient):
        self.c = client
        self.ingest_ms: list[float] = []
        self.sent: list[dict] = []
        self.n = 0

    def send(self, etype: str, txn: str, order: str, cust: str, amount: float | None = None) -> dict:
        self.n += 1
        evt = {"event_id": f"evt_eval_{self.n}", "event_type": etype, "occurred_at": ts(),
               "tenant_id": "demo_shop", "transaction_ref": txn, "order_ref": order,
               "customer_ref": cust, "currency": "INR"}
        if amount is not None:
            evt["amount"] = amount
        t0 = time.perf_counter()
        r = self.c.post("/events", json=evt, headers=H)
        self.ingest_ms.append((time.perf_counter() - t0) * 1000)
        assert r.status_code == 202, r.text
        self.sent.append(evt)
        return r.json()


def build_case(run: Runner, kind: str, i: int, rng: random.Random) -> dict:
    txn, order, cust = f"txn_{i}", f"order_{i}", f"cust_{i}"
    low = round(rng.uniform(99, ESCALATE_ABOVE - 1), 2)
    high = round(rng.uniform(ESCALATE_ABOVE + 1, 50000), 2)
    case = {"kind": kind, "txn": txn, "order": order, "cust": cust}
    if kind == "happy":
        run.send("payment.succeeded", txn, order, cust, low)
        run.send("order.created", txn, order, cust)
    elif kind == "retry_then_success":
        run.send("payment.failed", txn, order, cust, low)
        run.send("payment.succeeded", txn, order, cust, low)
        run.send("order.created", txn, order, cust)
    elif kind == "late_order_within_grace":
        run.send("payment.succeeded", txn, order, cust, low)
        case["deferred_order"] = True  # order sent after a first, in-grace detection pass
    elif kind in ("silent_failure", "order_arrives_before_approval"):
        run.send("payment.succeeded", txn, order, cust, low)
    elif kind == "silent_failure_high_value":
        run.send("payment.succeeded", txn, order, cust, high)
    elif kind == "duplicate_payment":
        run.send("payment.succeeded", txn + "_a", order, cust, low)
        run.send("payment.succeeded", txn + "_b", order, cust, low)
        run.send("order.created", txn + "_a", order, cust)
        case["txn"] = txn + "_b"  # the duplicate charge that should be flagged
    return case


def pct(a: int, b: int) -> str:
    return "n/a" if b == 0 else f"{100 * a / b:.1f}%"


def p95(values: list[float]) -> float:
    return sorted(values)[max(0, int(len(values) * 0.95) - 1)] if values else 0.0


def main(n_cases: int, seed: int, out: Path) -> dict:
    rng = random.Random(seed)
    kinds = list(EXPECTED)
    with TestClient(app) as c:
        c.post("/demo/reset", headers=H)
        gateway.reset()
        run = Runner(c)
        cases = [build_case(run, kinds[i % len(kinds)], i, rng) for i in range(n_cases)]

        # Pass 1: still inside grace period. Nothing may be opened yet.
        c.post("/detection/run?fast_forward_seconds=0", headers=H)
        early = c.get("/incidents", headers=H).json()
        opened_in_grace = sum(i["type"] == "ORDER_NOT_CREATED_AFTER_PAYMENT" for i in early)
        duplicates_immediate = sum(i["type"] == "DUPLICATE_PAYMENT" for i in early)
        for case in cases:
            if case.get("deferred_order"):
                run.send("order.created", case["txn"], case["order"], case["cust"])

        # Webhook replay: resend every event already delivered.
        replays = [run.c.post("/events", json=e, headers=H).json()["status"] for e in list(run.sent)]
        replay_ignored = sum(s == "duplicate_ignored" for s in replays)

        # Pass 2: after the grace period.
        t0 = time.perf_counter()
        opened = c.post("/detection/run?fast_forward_seconds=60", headers=H).json()["opened"]
        detect_ms = (time.perf_counter() - t0) * 1000
        # Extra passes must not open anything new (idempotent detection).
        reopened = sum(len(c.post("/detection/run?fast_forward_seconds=120", headers=H).json()["opened"])
                       for _ in range(2))

        incidents = c.get("/incidents", headers=H).json()
        by_txn = defaultdict(list)
        for inc in incidents:
            by_txn[inc["transaction_ref"]].append(inc)

        # Score detection and routing.
        per_kind = defaultdict(Counter)
        tp = fn = fp = tn = routed_ok = 0
        for case in cases:
            exp_type, exp_state = EXPECTED[case["kind"]]
            got = by_txn.get(case["txn"], [])
            k = per_kind[case["kind"]]
            k["cases"] += 1
            if exp_type is None:
                if got:
                    fp += 1
                    k["wrong"] += 1
                else:
                    tn += 1
                    k["correct"] += 1
                continue
            match = [g for g in got if g["type"] == exp_type]
            if not match:
                fn += 1
                k["wrong"] += 1
                continue
            tp += 1
            if match[0]["state"] == exp_state:
                routed_ok += 1
                k["correct"] += 1
            else:
                k["wrong"] += 1
            case["incident"] = match[0]["id"]

        # Race: order shows up after detection but before a human approves.
        for case in cases:
            if case["kind"] == "order_arrives_before_approval":
                run.send("order.created", case["txn"], case["order"], case["cust"])

        # Approve every awaiting incident, then try to approve again.
        refunds, race_dismissed, race_refunded, approve_ms, double_blocked, double_tried = 0, 0, 0, [], 0, 0
        for case in cases:
            inc_id = case.get("incident")
            if not inc_id or EXPECTED[case["kind"]][1] != "awaiting_approval":
                continue
            t0 = time.perf_counter()
            r = c.post(f"/incidents/{inc_id}/approve", json={"actor": "eval"}, headers=H).json()
            approve_ms.append((time.perf_counter() - t0) * 1000)
            if case["kind"] == "order_arrives_before_approval":
                race_dismissed += r["state"] == "dismissed"
                race_refunded += r["state"] == "resolved"
            else:
                refunds += r["state"] == "resolved"
            double_tried += 1
            double_blocked += c.post(f"/incidents/{inc_id}/approve", json={"actor": "eval"},
                                     headers=H).status_code == 409
        refund_rows = len(gateway._refunds)

        # Chatbot: every customer with a detected silent failure asks about it.
        asked = matched = 0
        for case in cases:
            if case["kind"] in ("silent_failure", "silent_failure_high_value") and case.get("incident"):
                asked += 1
                r = c.post("/support/query", headers=H, json={
                    "customer_ref": case["cust"], "message": "My money was deducted, where is my order?"}).json()
                matched += bool(r["case_id"] == case["incident"] and r["proactively_detected"])

        # Provider outage: detection must park, not guess, then recover.
        c.post("/demo/reset", headers=H)
        gateway.reset()
        out_run = Runner(c)
        outage_n = 20
        for i in range(outage_n):
            out_run.send("payment.succeeded", f"txn_out_{i}", f"order_out_{i}", f"cust_out_{i}", 500)
        c.post("/demo/gateway?reachable=false", headers=H)
        c.post("/detection/run?fast_forward_seconds=60", headers=H)
        parked = sum(i["state"] == "verification_pending" for i in c.get("/incidents", headers=H).json())
        c.post("/demo/gateway?reachable=true", headers=H)
        c.post("/detection/run?fast_forward_seconds=60", headers=H)
        recovered = sum(i["state"] == "awaiting_approval" for i in c.get("/incidents", headers=H).json())

        # Sensitive-field rejection.
        bad_fields = ["card_number", "cvv", "otp", "password", "api_secret"]
        rejected = sum(c.post("/events", headers=H, json={
            "event_id": f"evt_bad_{f}", "event_type": "payment.succeeded", "occurred_at": ts(),
            "tenant_id": "demo_shop", "transaction_ref": "txn_bad", "amount": 1, f: "x"}).status_code == 422
            for f in bad_fields)

    expected_positive = tp + fn
    should_refund = sum(1 for cs in cases if cs["kind"] in ("silent_failure", "duplicate_payment"))
    results = {
        "cases": n_cases, "events": len(run.sent), "seed": seed,
        "detection_recall": pct(tp, expected_positive), "tp": tp, "fn": fn,
        "false_positives": fp, "negatives": fp + tn,
        "routing_accuracy": pct(routed_ok, tp),
        "opened_in_grace": opened_in_grace, "duplicates_immediate": duplicates_immediate,
        "dup_total": sum(1 for cs in cases if cs["kind"] == "duplicate_payment"), "reopened": reopened,
        "replay_ignored": f"{replay_ignored}/{len(replays)}",
        "refunds": refunds, "should_refund": should_refund, "refund_rows": refund_rows,
        "double_blocked": f"{double_blocked}/{double_tried}",
        "race_dismissed": race_dismissed, "race_refunded": race_refunded,
        "race_total": sum(1 for cs in cases if cs["kind"] == "order_arrives_before_approval"),
        "chat_matched": f"{matched}/{asked}",
        "outage_parked": f"{parked}/{outage_n}", "outage_recovered": f"{recovered}/{outage_n}",
        "sensitive_rejected": f"{rejected}/{len(bad_fields)}",
        "ingest_p50": statistics.median(run.ingest_ms), "ingest_p95": p95(run.ingest_ms),
        "detect_ms": detect_ms, "detect_per_incident": detect_ms / max(1, len(opened)),
        "approve_p50": statistics.median(approve_ms) if approve_ms else 0,
        "per_kind": per_kind,
    }
    write_report(results, out)
    return results


def write_report(r: dict, out: Path) -> None:
    rows = "\n".join(
        f"| {LABEL[k]} | {r['per_kind'][k]['cases']} | {r['per_kind'][k]['correct']} | {r['per_kind'][k]['wrong']} |"
        for k in EXPECTED)
    md = f"""# Evaluation Results (scripted, measured)

Generated by `python scripts/evaluate.py --cases {r['cases']} --seed {r['seed']}` on {datetime.now().strftime('%d %b %Y %H:%M')}.

> **Scope:** {r['cases']} synthetic cases ({r['events']} events) with known expected outcomes, sent through the real
> API and pipeline. Payment provider and refunds are **mocked**; everything runs in one process on a laptop-class
> machine. These numbers show the system behaves as designed on these scenarios. **They are not production accuracy.**

## Headline

| Metric | Result |
|---|---|
| Silent-failure / duplicate detection (recall) | **{r['detection_recall']}** ({r['tp']} of {r['tp'] + r['fn']}) |
| False alarms on healthy flows (incl. retries, late orders) | **{r['false_positives']} of {r['negatives']}** |
| Correct routing (approval vs. human escalation) | **{r['routing_accuracy']}** |
| Replayed webhooks ignored | **{r['replay_ignored']}** |
| Duplicate refunds | **{r['refund_rows'] - r['refunds'] - r['race_refunded']}** ({r['refunds']} refunds for {r['should_refund']} refundable cases) |
| Second approval blocked | **{r['double_blocked']}** |
| Order appeared before approval → no refund | **{r['race_dismissed']} of {r['race_total']}** (refunded by mistake: {r['race_refunded']}) |
| Customer chat linked to the case we already found | **{r['chat_matched']}** |
| Provider outage: parked instead of guessing / recovered | **{r['outage_parked']}** / **{r['outage_recovered']}** |
| Sensitive fields (card, CVV, OTP, password, secret) rejected | **{r['sensitive_rejected']}** |
| Missing-order incidents opened before the grace period ended | **{r['opened_in_grace']}** |
| Double charges flagged immediately (no wait needed) | **{r['duplicates_immediate']} of {r['dup_total']}** |
| New incidents on repeated detection runs | **{r['reopened']}** |

## Speed (in-process, mocked provider)

| Step | Time |
|---|---|
| Event ingestion, p50 / p95 | {r['ingest_p50']:.1f} ms / {r['ingest_p95']:.1f} ms |
| One detection pass over all cases | {r['detect_ms']:.0f} ms (~{r['detect_per_incident']:.1f} ms per incident opened) |
| Approve → verify → mock refund → verify, p50 | {r['approve_p50']:.1f} ms |
| Detection latency in a live run | grace period (15 s demo setting) + reconciler interval (5 s) |

## By scenario

| Scenario | Cases | Correct | Wrong |
|---|---|---|---|
{rows}

## Not measured

Real payment-provider latency, refund settlement time, concurrency under load, LLM-mode explanation quality,
customer satisfaction and cost savings.
"""
    out.write_text(md, encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cases", type=int, default=210)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--out", default=str(ROOT / "docs" / "10_EVALUATION_RESULTS.md"))
    a = p.parse_args()
    res = main(a.cases, a.seed, Path(a.out))
    print(f"recall {res['detection_recall']} · false positives {res['false_positives']}/{res['negatives']} · "
          f"routing {res['routing_accuracy']} · replay ignored {res['replay_ignored']} · "
          f"duplicate refunds {res['refund_rows'] - res['refunds'] - res['race_refunded']} · chat {res['chat_matched']}")
    print(f"report written to {a.out}")
