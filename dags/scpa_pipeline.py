"""
Airflow DAG: SCPA Analytics Pipeline
Schedule: daily at 06:00 UTC

Tasks:
  1. ingest_data      — export processed CSVs from DB (or load raw files)
  2. validate_data    — run anomaly detection checks, write to anomaly_log
  3. send_alerts      — send notifications for out-of-tolerance metrics
  4. export_reports   — refresh processed/ exports for BI consumers
"""

from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.operators.python import PythonOperator

import sys
PIPELINE_DIR = Path(__file__).resolve().parent.parent / "pipeline"
sys.path.insert(0, str(PIPELINE_DIR))

default_args = {
    "owner":            "scpa-team",
    "depends_on_past":  False,
    "email_on_failure": False,
    "email_on_retry":   False,
    "retries":          1,
    "retry_delay":      timedelta(minutes=5),
}

with DAG(
    dag_id="scpa_analytics_pipeline",
    default_args=default_args,
    description="Supply Chain & Procurement Analytics daily pipeline",
    schedule_interval="0 6 * * *",
    start_date=datetime(2024, 1, 1),
    catchup=False,
    tags=["scpa", "procurement", "supply-chain"],
) as dag:

    def task_ingest():
        from ingestion import export_to_csv
        export_to_csv()

    def task_validate():
        from validation import run_all_checks
        anomalies = run_all_checks()
        return len(anomalies)

    def task_alert(**context):
        from alerting import run_alerts
        run_alerts()

    def task_export():
        from ingestion import export_to_csv
        export_to_csv()

    ingest = PythonOperator(
        task_id="ingest_data",
        python_callable=task_ingest,
    )

    validate = PythonOperator(
        task_id="validate_data",
        python_callable=task_validate,
    )

    alert = PythonOperator(
        task_id="send_alerts",
        python_callable=task_alert,
        provide_context=True,
    )

    export = PythonOperator(
        task_id="export_reports",
        python_callable=task_export,
    )

    ingest >> validate >> alert >> export
