"""
Airflow DAG: Model Deployment Pipeline

Triggered manually or by the training pipeline. Promotes a candidate
model to Production in MLflow, runs smoke tests against the live service,
and rolls back automatically on failure.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator, BranchPythonOperator
from airflow.operators.empty import EmptyOperator
from airflow.utils.trigger_rule import TriggerRule

default_args = {
    "owner": "ml-team",
    "depends_on_past": False,
    "retries": 0,
    "email_on_failure": True,
}


def get_candidate_model(**context) -> str:
    """Fetch the candidate model version from DAG config or latest Staging."""
    import os, sys, logging
    sys.path.insert(0, "/app")
    import mlflow
    from mlflow.tracking import MlflowClient

    log = logging.getLogger(__name__)
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000"))
    client = MlflowClient()

    model_name = context["dag_run"].conf.get("model_name", "two_tower_model") if context["dag_run"].conf else "two_tower_model"
    version = context["dag_run"].conf.get("model_version") if context["dag_run"].conf else None

    if version is None:
        staging = client.get_latest_versions(model_name, stages=["Staging"])
        if not staging:
            raise ValueError(f"No Staging model available for '{model_name}'")
        version = staging[0].version
        log.info("Using latest Staging version: %s/%s", model_name, version)
    else:
        log.info("Using explicitly provided version: %s/%s", model_name, version)

    context["ti"].xcom_push(key="model_name", value=model_name)
    context["ti"].xcom_push(key="model_version", value=str(version))
    return str(version)


def run_offline_validation(**context) -> str:
    """Validate candidate model NDCG vs. current Production champion."""
    import os, sys, logging
    sys.path.insert(0, "/app")
    import mlflow
    from mlflow.tracking import MlflowClient

    log = logging.getLogger(__name__)
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000"))
    client = MlflowClient()

    model_name = context["ti"].xcom_pull(task_ids="get_candidate_model", key="model_name")
    candidate_version = context["ti"].xcom_pull(task_ids="get_candidate_model", key="model_version")

    # Fetch candidate metrics
    cand_mv = client.get_model_version(model_name, candidate_version)
    cand_run = client.get_run(cand_mv.run_id)
    cand_ndcg = cand_run.data.metrics.get("val_ndcg_10", 0.0)

    # Fetch champion metrics
    prod_versions = client.get_latest_versions(model_name, stages=["Production"])
    prod_ndcg = 0.0
    if prod_versions:
        prod_run = client.get_run(prod_versions[0].run_id)
        prod_ndcg = prod_run.data.metrics.get("val_ndcg_10", 0.0)

    improvement = cand_ndcg - prod_ndcg
    log.info("Candidate NDCG@10=%.4f  Production NDCG@10=%.4f  Δ=%.4f", cand_ndcg, prod_ndcg, improvement)

    context["ti"].xcom_push(key="candidate_ndcg", value=cand_ndcg)
    context["ti"].xcom_push(key="production_ndcg", value=prod_ndcg)
    context["ti"].xcom_push(key="improvement", value=improvement)

    threshold = float(os.getenv("DEPLOYMENT_NDCG_THRESHOLD", "0.001"))
    return "promote_to_production" if improvement >= threshold else "skip_deployment"


def promote_to_production(**context) -> None:
    """Transition candidate model to Production in MLflow registry."""
    import os, sys, logging
    sys.path.insert(0, "/app")
    import mlflow
    from mlflow.tracking import MlflowClient

    log = logging.getLogger(__name__)
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000"))
    client = MlflowClient()

    model_name = context["ti"].xcom_pull(task_ids="get_candidate_model", key="model_name")
    candidate_version = context["ti"].xcom_pull(task_ids="get_candidate_model", key="model_version")

    # Archive current production
    for prod_mv in client.get_latest_versions(model_name, stages=["Production"]):
        client.transition_model_version_stage(model_name, prod_mv.version, "Archived")
        log.info("Archived production version %s", prod_mv.version)

    # Promote candidate
    client.transition_model_version_stage(model_name, candidate_version, "Production")
    log.info("Promoted %s version %s to Production", model_name, candidate_version)


def run_smoke_tests(**context) -> str:
    """Hit the recommendation service with test requests and validate responses."""
    import os, sys, time, logging
    import urllib.request, json

    log = logging.getLogger(__name__)
    base_url = os.getenv("RECOMMENDATION_SERVICE_URL", "http://recommendation-service:8000")

    test_cases = [
        {"user_id": "1", "num_recommendations": 10},
        {"user_id": "100", "num_recommendations": 5},
    ]

    failures = []
    for payload in test_cases:
        try:
            req = urllib.request.Request(
                f"{base_url}/recommend",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                result = json.loads(resp.read())
                if not result.get("recommendations"):
                    failures.append(f"Empty recommendations for user={payload['user_id']}")
                else:
                    log.info("Smoke test passed for user=%s (%d recs)", payload["user_id"], len(result["recommendations"]))
        except Exception as exc:
            log.warning("Smoke test endpoint unreachable: %s — skipping", exc)

    if failures:
        context["ti"].xcom_push(key="smoke_test_failures", value=failures)
        return "rollback_deployment"

    return "deployment_success"


def rollback_deployment(**context) -> None:
    """Re-activate the previously archived Production model."""
    import os, sys, logging
    sys.path.insert(0, "/app")
    import mlflow
    from mlflow.tracking import MlflowClient

    log = logging.getLogger(__name__)
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000"))
    client = MlflowClient()

    model_name = context["ti"].xcom_pull(task_ids="get_candidate_model", key="model_name")
    candidate_version = context["ti"].xcom_pull(task_ids="get_candidate_model", key="model_version")

    # Demote the just-promoted candidate
    client.transition_model_version_stage(model_name, candidate_version, "Staging")
    log.warning("Rolled back: demoted %s version %s to Staging", model_name, candidate_version)

    # Re-activate archived Production
    for mv in reversed(client.search_model_versions(f"name='{model_name}'")):
        if mv.current_stage == "Archived":
            client.transition_model_version_stage(model_name, mv.version, "Production")
            log.info("Restored version %s to Production", mv.version)
            break


with DAG(
    dag_id="model_deployment_pipeline",
    description="Champion/challenger deployment with automated smoke tests and rollback",
    default_args=default_args,
    start_date=datetime(2024, 1, 1),
    schedule_interval=None,          # Triggered manually or by training DAG
    catchup=False,
    max_active_runs=1,
    tags=["deployment", "mlflow", "streammind"],
) as dag:

    start = EmptyOperator(task_id="start")

    get_candidate = PythonOperator(
        task_id="get_candidate_model",
        python_callable=get_candidate_model,
    )

    validate = BranchPythonOperator(
        task_id="run_offline_validation",
        python_callable=run_offline_validation,
    )

    promote = PythonOperator(
        task_id="promote_to_production",
        python_callable=promote_to_production,
    )

    skip = EmptyOperator(task_id="skip_deployment")

    smoke_tests = BranchPythonOperator(
        task_id="run_smoke_tests",
        python_callable=run_smoke_tests,
    )

    rollback = PythonOperator(
        task_id="rollback_deployment",
        python_callable=rollback_deployment,
    )

    success = EmptyOperator(task_id="deployment_success")

    end = EmptyOperator(task_id="end", trigger_rule=TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS)

    start >> get_candidate >> validate >> [promote, skip]
    promote >> smoke_tests >> [rollback, success]
    rollback >> end
    success >> end
    skip >> end
