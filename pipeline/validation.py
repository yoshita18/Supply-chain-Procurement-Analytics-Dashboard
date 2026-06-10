"""
Data validation and anomaly detection module.
Runs checks on the live DB and writes findings to anomaly_log.
"""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH  = BASE_DIR / "db" / "scpa.db"

# ── Thresholds ────────────────────────────────────────────────────────────────

THRESHOLDS = {
    "on_time_delivery_pct": {"warn": 85.0, "critical": 75.0},
    "quality_score":        {"warn": 80.0, "critical": 65.0},
    "defect_rate_pct":      {"warn": 5.0,  "critical": 10.0},
    "fill_rate_pct":        {"warn": 88.0, "critical": 80.0},
    "invoice_overdue_days": {"warn": 15,   "critical": 30},
    "spend_spike_pct":      {"warn": 30.0, "critical": 60.0},  # month-over-month
}


@dataclass
class AnomalyRecord:
    entity_type  : str
    entity_id    : str
    metric       : str
    actual_value : float
    expected_min : float | None = None
    expected_max : float | None = None
    severity     : str = "Low"
    anomaly_id   : str = field(default_factory=lambda: f"ANO-{uuid.uuid4().hex[:8].upper()}")
    detected_at  : str = field(default_factory=lambda: datetime.utcnow().isoformat())


def _severity(value, metric, higher_is_worse=False):
    t = THRESHOLDS.get(metric, {})
    warn, crit = t.get("warn"), t.get("critical")
    if warn is None:
        return "Low"
    if higher_is_worse:
        if value >= crit:   return "Critical"
        if value >= warn:   return "High"
        return "Medium"
    else:
        if value <= crit:   return "Critical"
        if value <= warn:   return "High"
        return "Medium"


def check_supplier_kpis(con: sqlite3.Connection) -> list[AnomalyRecord]:
    anomalies = []
    latest_month = pd.read_sql(
        "SELECT MAX(period_month) AS m FROM supplier_performance", con
    ).iloc[0]["m"]

    df = pd.read_sql(
        "SELECT * FROM supplier_performance WHERE period_month = ?",
        con, params=(latest_month,)
    )

    for _, row in df.iterrows():
        sid = row["supplier_id"]

        for metric, higher_is_worse in [
            ("on_time_delivery_pct", False),
            ("quality_score", False),
            ("defect_rate_pct", True),
            ("fill_rate_pct", False),
        ]:
            val = row[metric]
            t   = THRESHOLDS[metric]
            warn = t["warn"]
            crit = t["critical"]
            breach = (val <= warn) if not higher_is_worse else (val >= warn)
            if breach:
                sev = _severity(val, metric, higher_is_worse)
                anomalies.append(AnomalyRecord(
                    entity_type  = "supplier",
                    entity_id    = sid,
                    metric       = metric,
                    actual_value = val,
                    expected_min = crit if not higher_is_worse else None,
                    expected_max = crit if higher_is_worse else None,
                    severity     = sev,
                ))
    return anomalies


def check_overdue_invoices(con: sqlite3.Connection) -> list[AnomalyRecord]:
    anomalies = []
    df = pd.read_sql("""
        SELECT i.invoice_id, i.due_date, i.invoice_amount,
               CAST(julianday('now') - julianday(i.due_date) AS INTEGER) AS days_overdue
        FROM invoices i
        WHERE i.status IN ('Pending','Approved')
          AND i.due_date < date('now')
    """, con)

    for _, row in df.iterrows():
        days = int(row["days_overdue"])
        t    = THRESHOLDS["invoice_overdue_days"]
        if days >= t["warn"]:
            sev = "Critical" if days >= t["critical"] else "High"
            anomalies.append(AnomalyRecord(
                entity_type  = "invoice",
                entity_id    = row["invoice_id"],
                metric       = "invoice_overdue_days",
                actual_value = days,
                expected_max = t["warn"],
                severity     = sev,
            ))
    return anomalies


def check_spend_spikes(con: sqlite3.Connection) -> list[AnomalyRecord]:
    """Flag suppliers whose month-over-month spend increased >30%."""
    anomalies = []
    df = pd.read_sql("""
        SELECT supplier_id, period_month, spend_usd
        FROM supplier_performance
        ORDER BY supplier_id, period_month
    """, con)

    for sid, grp in df.groupby("supplier_id"):
        grp = grp.sort_values("period_month").reset_index(drop=True)
        if len(grp) < 2:
            continue
        latest   = grp.iloc[-1]
        previous = grp.iloc[-2]
        if previous["spend_usd"] == 0:
            continue
        pct_change = (latest["spend_usd"] - previous["spend_usd"]) / previous["spend_usd"] * 100
        t = THRESHOLDS["spend_spike_pct"]
        if pct_change >= t["warn"]:
            sev = "Critical" if pct_change >= t["critical"] else "High"
            anomalies.append(AnomalyRecord(
                entity_type  = "supplier",
                entity_id    = str(sid),
                metric       = "spend_spike_pct",
                actual_value = round(pct_change, 1),
                expected_max = t["warn"],
                severity     = sev,
            ))
    return anomalies


def check_statistical_outliers(con: sqlite3.Connection) -> list[AnomalyRecord]:
    """Z-score based outlier detection on quality_score."""
    anomalies = []
    df = pd.read_sql(
        "SELECT supplier_id, quality_score FROM supplier_performance "
        "WHERE period_month >= date('now', '-6 months')",
        con,
    )
    if df.empty:
        return anomalies

    mean = df["quality_score"].mean()
    std  = df["quality_score"].std()
    if std == 0:
        return anomalies

    df["z"] = (df["quality_score"] - mean) / std
    outliers = df[df["z"] < -2.5]
    for _, row in outliers.iterrows():
        anomalies.append(AnomalyRecord(
            entity_type  = "supplier",
            entity_id    = row["supplier_id"],
            metric       = "quality_score_zscore",
            actual_value = round(row["quality_score"], 1),
            expected_min = round(mean - 2 * std, 1),
            severity     = "High",
        ))
    return anomalies


def run_all_checks(db_path: Path = DB_PATH) -> list[AnomalyRecord]:
    con = sqlite3.connect(db_path)
    all_anomalies: list[AnomalyRecord] = []

    checks = [
        check_supplier_kpis,
        check_overdue_invoices,
        check_spend_spikes,
        check_statistical_outliers,
    ]
    for fn in checks:
        try:
            found = fn(con)
            all_anomalies.extend(found)
            print(f"  {fn.__name__}: {len(found)} anomalies")
        except Exception as e:
            print(f"  {fn.__name__} FAILED: {e}")

    # Persist to anomaly_log (clear previous run first)
    cur = con.cursor()
    cur.execute("DELETE FROM anomaly_log")
    cur.executemany(
        "INSERT INTO anomaly_log VALUES (?,?,?,?,?,?,?,?,?,?)",
        [
            (
                a.anomaly_id, a.detected_at, a.entity_type, a.entity_id,
                a.metric, a.actual_value, a.expected_min, a.expected_max,
                a.severity, 0,
            )
            for a in all_anomalies
        ],
    )
    con.commit()
    con.close()

    print(f"Total anomalies detected: {len(all_anomalies)}")
    return all_anomalies


if __name__ == "__main__":
    run_all_checks()
