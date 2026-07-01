"""
Airflow DAG: Feature Generation Pipeline

Runs daily after data pipeline. Reads processed interactions,
computes batch features (user profiles, item stats, temporal),
and materialises them into Redis (online) and S3/disk (offline).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.operators.empty import EmptyOperator

default_args = {
    "owner": "ml-team",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "email_on_failure": True,
}


def compute_user_features(**context) -> int:
    """Compute per-user aggregate features and persist them."""
    import sys, pandas as pd, json
    sys.path.insert(0, "/app")
    from pathlib import Path
    import logging

    log = logging.getLogger(__name__)
    data_dir = Path("data/datasets/processed")
    train = pd.read_parquet(data_dir / "train.parquet")
    users = pd.read_parquet(data_dir / "users.parquet")

    # Aggregate interaction features
    user_agg = (
        train.groupby("user_id")
        .agg(
            total_interactions=("item_id", "count"),
            avg_rating=("rating", "mean"),
            unique_items=("item_id", "nunique"),
            max_timestamp=("timestamp", "max"),
        )
        .reset_index()
    )
    user_feats = users.merge(user_agg, on="user_id", how="left").fillna(0)

    # Persist offline
    out_path = Path("data/features/user_features.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    user_feats.to_parquet(out_path, index=False)

    log.info("User features computed for %d users", len(user_feats))
    context["ti"].xcom_push(key="user_feature_count", value=len(user_feats))
    return len(user_feats)


def compute_item_features(**context) -> int:
    """Compute per-item aggregate features."""
    import sys, pandas as pd
    sys.path.insert(0, "/app")
    from pathlib import Path
    import logging

    log = logging.getLogger(__name__)
    data_dir = Path("data/datasets/processed")
    train = pd.read_parquet(data_dir / "train.parquet")
    movies = pd.read_parquet(data_dir / "movies.parquet")

    item_agg = (
        train.groupby("item_id")
        .agg(
            num_ratings=("user_id", "count"),
            avg_rating=("rating", "mean"),
            rating_std=("rating", "std"),
            num_raters=("user_id", "nunique"),
        )
        .reset_index()
    ).fillna(0)

    item_feats = movies.merge(item_agg, on="item_id", how="left").fillna(0)

    out_path = Path("data/features/item_features.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    item_feats.to_parquet(out_path, index=False)

    log.info("Item features computed for %d items", len(item_feats))
    context["ti"].xcom_push(key="item_feature_count", value=len(item_feats))
    return len(item_feats)


def materialise_to_online_store(**context) -> dict:
    """Push batch-computed features into Redis online store."""
    import sys, pandas as pd, json
    sys.path.insert(0, "/app")
    from pathlib import Path
    import logging

    log = logging.getLogger(__name__)

    try:
        from src.features.feature_store import FeatureStoreClient
        client = FeatureStoreClient()

        user_feats = pd.read_parquet("data/features/user_features.parquet")
        item_feats = pd.read_parquet("data/features/item_features.parquet")

        # Push user features
        written_users = 0
        for _, row in user_feats.iterrows():
            feats = row.drop("user_id").to_dict()
            feats = {k: float(v) if hasattr(v, "item") else v for k, v in feats.items()}
            client.set_user_features(str(int(row["user_id"])), feats)
            written_users += 1

        # Push item features (bulk)
        item_dict = {}
        for _, row in item_feats.iterrows():
            feats = row.drop("item_id").to_dict()
            feats = {k: float(v) if hasattr(v, "item") else v for k, v in feats.items()}
            item_dict[str(int(row["item_id"]))] = feats
        client.bulk_set_item_features(item_dict)

        log.info("Materialised %d users, %d items to Redis", written_users, len(item_dict))
        return {"users_written": written_users, "items_written": len(item_dict)}

    except Exception as exc:
        log.warning("Redis not available, skipping materialisation: %s", exc)
        return {"users_written": 0, "items_written": 0, "error": str(exc)}


def compute_popularity_scores(**context) -> None:
    """Compute item popularity scores and update trending sorted set."""
    import sys, pandas as pd
    sys.path.insert(0, "/app")
    from pathlib import Path
    import logging

    log = logging.getLogger(__name__)
    data_dir = Path("data/datasets/processed")
    train = pd.read_parquet(data_dir / "train.parquet")

    # Time-decayed popularity: recent interactions count more
    now = train["timestamp"].max()
    days_old = (now - train["timestamp"]).dt.total_seconds() / 86400
    train = train.copy()
    train["decay_weight"] = 0.95 ** days_old
    popular = train.groupby("item_id")["decay_weight"].sum().reset_index()
    popular.columns = ["item_id", "popularity_score"]
    popular = popular.sort_values("popularity_score", ascending=False)

    out_path = Path("data/features/popularity_scores.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    popular.to_parquet(out_path, index=False)

    try:
        from src.features.feature_store import FeatureStoreClient
        client = FeatureStoreClient()
        for _, row in popular.head(1000).iterrows():
            client.update_trending_score(str(int(row["item_id"])), float(row["popularity_score"]))
        log.info("Updated trending scores for top-1000 items")
    except Exception as exc:
        log.warning("Could not update trending in Redis: %s", exc)


with DAG(
    dag_id="feature_generation_pipeline",
    description="Daily batch feature computation and materialisation",
    default_args=default_args,
    start_date=datetime(2024, 1, 1),
    schedule_interval="@daily",
    catchup=False,
    max_active_runs=1,
    tags=["features", "daily", "streammind"],
) as dag:

    start = EmptyOperator(task_id="start")

    user_features = PythonOperator(
        task_id="compute_user_features",
        python_callable=compute_user_features,
    )

    item_features = PythonOperator(
        task_id="compute_item_features",
        python_callable=compute_item_features,
    )

    materialise = PythonOperator(
        task_id="materialise_to_online_store",
        python_callable=materialise_to_online_store,
    )

    popularity = PythonOperator(
        task_id="compute_popularity_scores",
        python_callable=compute_popularity_scores,
    )

    end = EmptyOperator(task_id="end")

    start >> [user_features, item_features] >> materialise >> popularity >> end
