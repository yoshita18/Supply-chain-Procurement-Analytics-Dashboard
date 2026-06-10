"""
Alerting module — reads anomaly_log and sends notifications.

Supported channels (configure via environment variables):
  - Console (always on)
  - Email via SMTP  (set ALERT_EMAIL_TO, SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS)
  - Slack webhook   (set SLACK_WEBHOOK_URL)
"""

import os
import json
import sqlite3
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path
from urllib import request as urllib_request

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH  = BASE_DIR / "db" / "scpa.db"


def _load_open_anomalies(con: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql("""
        SELECT anomaly_id, detected_at, entity_type, entity_id,
               metric, actual_value, expected_min, expected_max, severity
        FROM anomaly_log
        WHERE resolved = 0
        ORDER BY
            CASE severity
                WHEN 'Critical' THEN 1
                WHEN 'High'     THEN 2
                WHEN 'Medium'   THEN 3
                ELSE 4
            END,
            detected_at DESC
    """, con)


def _format_text_report(df: pd.DataFrame) -> str:
    if df.empty:
        return "No open anomalies — all metrics within tolerance."
    lines = [
        "=== SCPA Dashboard — Anomaly Alert Report ===",
        f"Open anomalies: {len(df)}",
        "",
    ]
    for sev, grp in df.groupby("severity"):
        lines.append(f"[{sev.upper()}] — {len(grp)} issue(s)")
        for _, row in grp.iterrows():
            lines.append(
                f"  • {row['entity_type'].capitalize()} {row['entity_id']} | "
                f"{row['metric']} = {row['actual_value']}"
            )
        lines.append("")
    return "\n".join(lines)


def alert_console(df: pd.DataFrame):
    print(_format_text_report(df))


def alert_email(df: pd.DataFrame):
    recipient = os.getenv("ALERT_EMAIL_TO")
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER")
    smtp_pass = os.getenv("SMTP_PASS")

    if not all([recipient, smtp_user, smtp_pass]):
        print("Email alerting skipped — SMTP env vars not configured.")
        return

    critical_count = len(df[df["severity"] == "Critical"])
    subject = (
        f"[CRITICAL] SCPA: {critical_count} critical anomaly(ies) detected"
        if critical_count else
        f"[ALERT] SCPA: {len(df)} anomaly(ies) require attention"
    )

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = smtp_user
    msg["To"]      = recipient
    msg.attach(MIMEText(_format_text_report(df), "plain"))

    with smtplib.SMTP(smtp_host, smtp_port) as server:
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.sendmail(smtp_user, recipient, msg.as_string())
    print(f"Email alert sent to {recipient}")


def alert_slack(df: pd.DataFrame):
    webhook_url = os.getenv("SLACK_WEBHOOK_URL")
    if not webhook_url:
        print("Slack alerting skipped — SLACK_WEBHOOK_URL not set.")
        return

    critical = df[df["severity"] == "Critical"]
    color    = "#FF0000" if not critical.empty else "#FFA500"

    blocks = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": "SCPA Anomaly Alert"},
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"*{len(df)} open anomaly(ies)* detected.\n"
                    f"Critical: {len(critical)}  |  "
                    f"High: {len(df[df['severity']=='High'])}  |  "
                    f"Medium: {len(df[df['severity']=='Medium'])}"
                ),
            },
        },
    ]
    for _, row in df.head(10).iterrows():
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"*[{row['severity']}]* `{row['entity_id']}` — "
                    f"{row['metric']} = *{row['actual_value']}*"
                ),
            },
        })

    payload = json.dumps({"blocks": blocks}).encode()
    req = urllib_request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    urllib_request.urlopen(req)
    print("Slack alert sent.")


def run_alerts(db_path: Path = DB_PATH):
    con = sqlite3.connect(db_path)
    df  = _load_open_anomalies(con)
    con.close()

    print(f"Running alerting pipeline — {len(df)} open anomaly(ies).")
    alert_console(df)
    alert_email(df)
    alert_slack(df)


if __name__ == "__main__":
    run_alerts()
