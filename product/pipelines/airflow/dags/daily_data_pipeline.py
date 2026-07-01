"""
Airflow DAG: Daily Data Pipeline

Runs daily. Downloads/refreshes data, validates quality,
versions with DVC, and triggers downstream feature generation.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.operators.empty import EmptyOperator
from airflow.utils.trigger_rule import TriggerRule

default_args = {
    "owner": "data-team",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=3),
    "email_on_failure": True,
}


def check_new_interactions(**context) -> dict:
    """Check if new interaction data is available."""
    from pathlib import Path
    import pandas as pd

    path = Path("data/datasets/processed/interactions.parquet")
    if not path.exists():
        return {"new_data": False, "count": 0}

    df = pd.read_parquet(path)
    count = len(df)
    context["ti"].xcom_push(key="interaction_count", value=count)
    return {"new_data": True, "count": count}


def run_data_quality_checks(**context) -> dict:
    """Run data quality checks using Great Expectations style assertions."""
    from pathlib import Path
    import pandas as pd
    import logging

    log = logging.getLogger(__name__)
    processed_dir = Path("data/datasets/processed")
    issues = []

    try:
        interactions = pd.read_parquet(processed_dir / "interactions.parquet")

        # Check 1: No null user_ids
        null_users = interactions["user_id"].isnull().sum()
        if null_users > 0:
            issues.append(f"Null user_ids: {null_users}")

        # Check 2: Rating range
        if "rating" in interactions.columns:
            bad_ratings = (~interactions["rating"].between(1, 5)).sum()
            if bad_ratings > 0:
                issues.append(f"Out-of-range ratings: {bad_ratings}")

        # Check 3: At least N interactions
        if len(interactions) < 100:
            issues.append(f"Too few interactions: {len(interactions)}")

        if issues:
            log.warning("Data quality issues found: %s", issues)
            context["ti"].xcom_push(key="dq_issues", value=issues)
            if len(issues) > 2:
                raise ValueError(f"Critical data quality failures: {issues}")

        log.info("Data quality checks passed. Rows: %d", len(interactions))
        return {"status": "passed", "row_count": len(interactions), "issues": issues}

    except FileNotFoundError:
        log.error("Processed data not found — run preprocess first")
        raise


def version_data_with_dvc(**context) -> None:
    """Track processed data with DVC."""
    import subprocess
    import logging

    log = logging.getLogger(__name__)
    try:
        subprocess.run(["dvc", "add", "data/datasets/processed"], check=True, capture_output=True)
        subprocess.run(["dvc", "push"], check=True, capture_output=True)
        log.info("Data versioned with DVC successfully")
    except subprocess.CalledProcessError as e:
        log.warning("DVC push failed (may not be configured): %s", e.stderr)


def update_event_simulation(**context) -> None:
    """Generate fresh simulated events for today."""
    import sys
    sys.path.insert(0, "/app")
    from data.scripts.generate_events import generate_events, load_entity_ids, save_to_file
    from pathlib import Path
    from datetime import datetime

    users, movies = load_entity_ids()
    events = generate_events(
        num_events=10_000,
        users=users,
        movies=movies,
        time_span_days=1,
    )
    output_file = Path(f"data/datasets/events/{datetime.now().strftime('%Y-%m-%d')}_events.jsonl")
    save_to_file(events, output_file)


with DAG(
    dag_id="daily_data_pipeline",
    description="Daily data refresh, quality checks, and DVC versioning",
    default_args=default_args,
    start_date=datetime(2024, 1, 1),
    schedule_interval="@daily",
    catchup=False,
    max_active_runs=1,
    tags=["data", "daily", "streammind"],
) as dag:

    start = EmptyOperator(task_id="start")

    check_data = PythonOperator(
        task_id="check_new_interactions",
        python_callable=check_new_interactions,
    )

    quality_check = PythonOperator(
        task_id="data_quality_checks",
        python_callable=run_data_quality_checks,
    )

    version_data = PythonOperator(
        task_id="version_data_dvc",
        python_callable=version_data_with_dvc,
    )

    simulate_events = PythonOperator(
        task_id="simulate_daily_events",
        python_callable=update_event_simulation,
    )

    end = EmptyOperator(task_id="end")

    start >> check_data >> quality_check >> version_data >> simulate_events >> end
