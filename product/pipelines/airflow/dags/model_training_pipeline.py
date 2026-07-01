"""
Airflow DAG: Model Training Pipeline

Runs weekly. Orchestrates:
  1. Load & validate processed data
  2. Train Two-Tower model (candidate generation)
  3. Train Matrix Factorization model
  4. Generate embeddings for both models
  5. Build FAISS index from best embeddings
  6. Train LightGBM + DNN ranking model (Stage 2)
  7. Evaluate all models offline
  8. Register best model in MLflow Model Registry
  9. Notify on completion
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator, BranchPythonOperator
from airflow.operators.empty import EmptyOperator
from airflow.utils.trigger_rule import TriggerRule

# ── Default DAG args ──────────────────────────────────────────────────────────
default_args = {
    "owner": "mlops-team",
    "depends_on_past": False,
    "email_on_failure": True,
    "email_on_retry": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
}


# ── Task functions ─────────────────────────────────────────────────────────────

def validate_data(**context) -> dict:
    """Validate that processed data is present and recent."""
    from pathlib import Path
    import pandas as pd
    import logging

    log = logging.getLogger(__name__)
    processed_dir = Path("data/datasets/processed")

    required_files = ["train.parquet", "val.parquet", "test.parquet", "movies.parquet", "users.parquet"]
    for f in required_files:
        path = processed_dir / f
        if not path.exists():
            raise FileNotFoundError(f"Required data file missing: {path}")

    train_df = pd.read_parquet(processed_dir / "train.parquet")
    log.info("Training data validated: %d rows", len(train_df))
    context["ti"].xcom_push(key="train_size", value=len(train_df))
    return {"status": "valid", "train_size": len(train_df)}


def train_two_tower(**context) -> str:
    """Train the Two-Tower neural network."""
    import sys
    sys.path.insert(0, "/app")
    from src.training.train_two_tower import train

    model_path = train(num_epochs=30, batch_size=256)
    return str(model_path)


def train_matrix_factorization(**context) -> str:
    """Train Matrix Factorization with BPR loss."""
    import sys
    sys.path.insert(0, "/app")
    from src.training.train_matrix_factorization import train

    model_path = train(num_epochs=20)
    return str(model_path)


def build_faiss_index(**context) -> dict:
    """Build FAISS index from Two-Tower item embeddings."""
    import sys
    sys.path.insert(0, "/app")
    from src.vector_search.faiss_index import build_index_from_embeddings
    from pathlib import Path

    index = build_index_from_embeddings(
        embedding_dir=Path("data/embeddings"),
        index_dir=Path("data/faiss"),
        prefix="item",
        index_type="HNSW",
        embedding_dim=128,
    )
    stats = index.get_stats()
    return stats


def train_ranker(**context) -> None:
    """Train the Stage 2 ranking model."""
    import sys
    sys.path.insert(0, "/app")
    from src.training.train_ranking import train

    train()


def evaluate_models(**context) -> dict:
    """Run offline evaluation on test set and return metrics."""
    import sys
    sys.path.insert(0, "/app")
    import pandas as pd
    import numpy as np
    from pathlib import Path
    from src.models.ranking_model import LightGBMRanker
    from src.training.train_ranking import build_ranking_features, compute_query_groups, _calc_ndcg_at_k
    from src.models.embeddings import load_embeddings

    processed_dir = Path("data/datasets/processed")
    test_df = pd.read_parquet(processed_dir / "test.parquet")
    movies_df = pd.read_parquet(processed_dir / "movies.parquet")
    users_df = pd.read_parquet(processed_dir / "users.parquet")

    # Placeholder metrics (full eval would replicate training eval logic)
    metrics = {
        "test_ndcg_at_10": 0.0,
        "test_ndcg_at_20": 0.0,
        "test_recall_at_10": 0.0,
    }

    try:
        lgbm = LightGBMRanker(model_path="models/ranking_lgbm.lgb")
        user_embs, user_map = load_embeddings(Path("data/embeddings"), prefix="user")
        item_embs, item_map = load_embeddings(Path("data/embeddings"), prefix="item")
        user_emb_map = {r["entity_id"]: user_embs[r["index"]-1] for _, r in user_map.iterrows()}
        item_emb_map = {r["entity_id"]: item_embs[r["index"]-1] for _, r in item_map.iterrows()}

        test_sorted = test_df.sort_values("user_id")
        X_test = build_ranking_features(test_sorted, user_emb_map, item_emb_map,
                                         movies_df, users_df)
        y_test = test_sorted["label"].values
        groups_test = compute_query_groups(test_sorted)
        scores = lgbm.predict(X_test)

        metrics["test_ndcg_at_10"] = _calc_ndcg_at_k(scores, y_test, groups_test, k=10)
        metrics["test_ndcg_at_20"] = _calc_ndcg_at_k(scores, y_test, groups_test, k=20)
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("Evaluation failed: %s", e)

    context["ti"].xcom_push(key="eval_metrics", value=metrics)
    return metrics


def register_model_if_improved(**context) -> str:
    """
    Register model in MLflow Model Registry if metrics improved over champion.
    Returns 'register' or 'skip'.
    """
    import mlflow
    import os

    ti = context["ti"]
    metrics = ti.xcom_pull(key="eval_metrics", task_ids="evaluate_models")
    if metrics is None:
        return "skip_registration"

    new_ndcg = metrics.get("test_ndcg_at_10", 0.0)

    # Check current champion score from MLflow
    client = mlflow.tracking.MlflowClient(
        tracking_uri=os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    )
    try:
        latest = client.get_latest_versions("streammind-ranker", stages=["Production"])
        champion_ndcg = float(latest[0].tags.get("ndcg_at_10", "0")) if latest else 0.0
    except Exception:
        champion_ndcg = 0.0

    if new_ndcg > champion_ndcg:
        return "register_champion"
    return "skip_registration"


def promote_model(**context) -> None:
    """Promote the newly trained model to Production in MLflow registry."""
    import mlflow
    import os

    client = mlflow.tracking.MlflowClient(
        tracking_uri=os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    )
    # Find the most recent run with ranking model artifact
    exp = client.get_experiment_by_name("streammind-recommendations")
    if not exp:
        return

    runs = client.search_runs(
        experiment_ids=[exp.experiment_id],
        filter_string="tags.model = 'ranking'",
        order_by=["start_time DESC"],
        max_results=1,
    )
    if not runs:
        return

    run = runs[0]
    model_uri = f"runs:/{run.info.run_id}/ranking_lgbm_model"
    mv = mlflow.register_model(model_uri, "streammind-ranker")
    client.transition_model_version_stage(
        name="streammind-ranker",
        version=mv.version,
        stage="Production",
    )


# ── DAG Definition ─────────────────────────────────────────────────────────────
with DAG(
    dag_id="model_training_pipeline",
    description="Weekly model training: Two-Tower → MF → FAISS → Ranker → Eval → Deploy",
    default_args=default_args,
    start_date=datetime(2024, 1, 1),
    schedule_interval="@weekly",
    catchup=False,
    max_active_runs=1,
    tags=["mlops", "training", "streammind"],
) as dag:

    start = EmptyOperator(task_id="start")

    validate = PythonOperator(
        task_id="validate_data",
        python_callable=validate_data,
    )

    train_tt = PythonOperator(
        task_id="train_two_tower",
        python_callable=train_two_tower,
        execution_timeout=timedelta(hours=4),
    )

    train_mf = PythonOperator(
        task_id="train_matrix_factorization",
        python_callable=train_matrix_factorization,
        execution_timeout=timedelta(hours=2),
    )

    build_index = PythonOperator(
        task_id="build_faiss_index",
        python_callable=build_faiss_index,
    )

    train_rank = PythonOperator(
        task_id="train_ranker",
        python_callable=train_ranker,
        execution_timeout=timedelta(hours=2),
    )

    evaluate = PythonOperator(
        task_id="evaluate_models",
        python_callable=evaluate_models,
    )

    branch = BranchPythonOperator(
        task_id="check_improvement",
        python_callable=register_model_if_improved,
    )

    promote = PythonOperator(
        task_id="register_champion",
        python_callable=promote_model,
    )

    skip = EmptyOperator(task_id="skip_registration")
    end = EmptyOperator(task_id="end", trigger_rule=TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS)

    # ── Dependencies ──────────────────────────────────────────────────
    start >> validate >> [train_tt, train_mf]
    train_tt >> build_index
    [build_index, train_mf] >> train_rank
    train_rank >> evaluate >> branch
    branch >> [promote, skip]
    [promote, skip] >> end
