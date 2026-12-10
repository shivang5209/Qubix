"""SQLite storage for the prototype. Swap for Postgres + a durable queue in production."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS demo_settings (
    name TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,              -- idempotency: replayed webhooks are ignored
    tenant_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    correlation_id TEXT,
    occurred_at TEXT NOT NULL,
    received_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
    tenant_id TEXT NOT NULL,
    transaction_ref TEXT NOT NULL,
    order_ref TEXT,
    customer_ref TEXT,
    amount REAL,
    currency TEXT,
    status TEXT NOT NULL,                   -- succeeded | failed
    refund_status TEXT,                     -- NULL | mock_refunded
    last_event_at TEXT NOT NULL,
    PRIMARY KEY (tenant_id, transaction_ref)
);
CREATE TABLE IF NOT EXISTS orders (
    tenant_id TEXT NOT NULL,
    order_ref TEXT NOT NULL,
    transaction_ref TEXT,
    customer_ref TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (tenant_id, order_ref)
);
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    type TEXT NOT NULL,
    severity TEXT NOT NULL,
    state TEXT NOT NULL,
    transaction_ref TEXT,
    order_ref TEXT,
    customer_ref TEXT,
    amount REAL,
    summary TEXT,
    evidence TEXT,
    analysis TEXT,
    policy_decision TEXT,
    outcome TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (tenant_id, type, transaction_ref)   -- one incident per failure, ever
);
CREATE TABLE IF NOT EXISTS actions (
    idempotency_key TEXT PRIMARY KEY,       -- one action per incident+type, ever
    incident_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT,
    actor TEXT NOT NULL,
    step TEXT NOT NULL,
    detail TEXT,
    ts TEXT NOT NULL
);
"""


def money(amount, currency: str | None = "INR") -> str:
    """1499.0 -> '₹1,499.00' for customer-facing text."""
    if amount is None:
        return ""
    symbol = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}.get((currency or "INR").upper())
    text = f"{float(amount):,.2f}"
    return f"{symbol}{text}" if symbol else f"{text} {currency}"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_ts(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@contextmanager
def connect():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)


def reset_db() -> None:
    with connect() as conn:
        for table in ("events", "payments", "orders", "incidents", "actions", "audit_log", "demo_settings"):
            conn.execute(f"DELETE FROM {table}")


def audit(conn, incident_id: str | None, actor: str, step: str, detail: dict | str | None = None) -> None:
    if isinstance(detail, dict):
        detail = json.dumps(detail)
    conn.execute(
        "INSERT INTO audit_log (incident_id, actor, step, detail, ts) VALUES (?,?,?,?,?)",
        (incident_id, actor, step, detail, now_iso()),
    )


def row_to_incident(row: sqlite3.Row) -> dict:
    data = dict(row)
    for key in ("evidence", "analysis", "policy_decision", "outcome"):
        data[key] = json.loads(data[key]) if data.get(key) else None
    return data
