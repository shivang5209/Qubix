"""Tenant audit reports shared by the dashboard and CSV download."""
import csv
from datetime import date, datetime, timedelta, timezone
from io import StringIO
from statistics import median

from .db import connect, parse_ts

COUNT_FIELDS = ("audit_events", "detected", "escalated", "resolved", "verified_mock_refunds")
REPORT_FIELDS = (*COUNT_FIELDS, "resolution_samples", "median_resolution_seconds")


def report_window(start: date | None, end: date | None) -> tuple[date, date]:
    today = datetime.now(timezone.utc).date()
    end = end or today
    start = start or end - timedelta(days=min(29, end.toordinal() - 1))
    if end > today or not 0 <= (end - start).days < 90:
        raise ValueError("Choose an ordered range of up to 90 UTC days ending today or earlier.")
    return start, end


def _counts() -> dict:
    return dict.fromkeys(COUNT_FIELDS, 0)


def _resolution_stats(durations: list[float]) -> dict:
    return {
        "resolution_samples": len(durations),
        "median_resolution_seconds": round(median(durations), 1) if durations else None,
    }


def audit_report(tenant_id: str, start: date, end: date) -> dict:
    limit = (end + timedelta(days=1)).isoformat()
    first = start.isoformat()
    daily = {(start + timedelta(days=i)).isoformat(): _counts()
             for i in range((end - start).days + 1)}
    durations = {day: [] for day in daily}

    with connect() as conn:
        conn.execute("BEGIN")
        activity = conn.execute("""
            SELECT date(ts) AS day, COUNT(*) AS total FROM audit_log
            WHERE tenant_id = ? AND julianday(ts) >= julianday(?) AND julianday(ts) < julianday(?)
            GROUP BY date(ts)
        """, (tenant_id, first, limit))
        for row in activity:
            daily[row["day"]]["audit_events"] = row["total"]

        outcomes = conn.execute("""
            WITH classified AS (
                SELECT a.id, a.incident_id, a.ts, i.created_at,
                    CASE WHEN a.step = 'incident_detected' THEN 'detected'
                         WHEN a.step GLOB 'state:*->escalated' OR a.step = 'case_opened_from_query'
                            THEN 'escalated'
                         WHEN a.step GLOB 'state:*->resolved' THEN 'resolved'
                    END AS metric,
                    CASE WHEN a.step = 'state:action_executed->resolved' AND a.actor = 'verifier'
                         THEN CASE WHEN json_valid(a.detail)
                                   THEN json_type(a.detail, '$.refund_id') = 'text' END
                    END AS refund_verified
                FROM audit_log a JOIN incidents i ON i.id = a.incident_id AND i.tenant_id = a.tenant_id
                WHERE a.tenant_id = ? AND julianday(a.ts) < julianday(?)
            ), candidates AS (
                SELECT id, incident_id, ts, created_at, metric FROM classified WHERE metric IS NOT NULL
                UNION ALL
                SELECT id, incident_id, ts, created_at, 'verified_mock_refunds'
                FROM classified WHERE refund_verified
            ), ranked AS (
                SELECT *, row_number() OVER (
                    PARTITION BY incident_id, metric ORDER BY julianday(ts), id
                ) AS occurrence
                FROM candidates
            )
            SELECT ts, date(ts) AS day, created_at, metric FROM ranked
            WHERE occurrence = 1 AND julianday(ts) >= julianday(?)
        """, (tenant_id, limit, first))
        for row in outcomes:
            day, metric = row["day"], row["metric"]
            daily[day][metric] += 1
            if metric == "resolved" and row["created_at"]:
                try:
                    elapsed = (parse_ts(row["ts"]) - parse_ts(row["created_at"])).total_seconds()
                except ValueError:
                    continue
                if elapsed >= 0:
                    durations[day].append(elapsed)

    totals = {field: sum(counts[field] for counts in daily.values()) for field in COUNT_FIELDS}
    totals.update(_resolution_stats([value for values in durations.values() for value in values]))
    return {
        "start": first, "end": end.isoformat(), "timezone": "UTC", "totals": totals,
        "daily": [{"date": day, **counts, **_resolution_stats(durations[day])}
                  for day, counts in daily.items()],
    }


def report_csv(report: dict) -> str:
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(("period", "start_utc", "end_utc", *REPORT_FIELDS))
    writer.writerow(("total", report["start"], report["end"],
                     *(report["totals"][key] for key in REPORT_FIELDS)))
    for row in report["daily"]:
        writer.writerow(("day", row["date"], row["date"], *(row[key] for key in REPORT_FIELDS)))
    return buffer.getvalue()
