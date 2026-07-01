"""
Airflow DAG: Embedding Generation Pipeline

Runs daily. Loads trained Two-Tower model, generates fresh user + item
embeddings, rebuilds the FAISS index, and pushes embeddings to Redis.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.operators.empty import EmptyOperator

default_args = {
    "owner": "ml-team",
    "depends_on_past": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=10),
    "email_on_failure": True,
}


def load_best_model(**context) -> str:
    """Fetch the latest Production Two-Tower model URI from MLflow."""
    import sys
    sys.path.insert(0, "/app")
    import os, logging
    import mlflow
    from mlflow.tracking import MlflowClient

    log = logging.getLogger(__name__)
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000"))
    client = MlflowClient()

    try:
        versions = client.get_latest_versions("two_tower_model", stages=["Production"])
        if versions:
            uri = versions[0].source
            context["ti"].xcom_push(key="model_uri", value=uri)
            log.info("Production model URI: %s", uri)
            return uri
    except Exception as exc:
        log.warning("MLflow lookup failed: %s — using disk model", exc)

    fallback = "models/checkpoints/two_tower_best.pt"
    context["ti"].xcom_push(key="model_uri", value=fallback)
    return fallback


def generate_item_embeddings(**context) -> int:
    """Generate and save item embeddings."""
    import sys
    sys.path.insert(0, "/app")
    import torch, pandas as pd
    from pathlib import Path
    import logging

    log = logging.getLogger(__name__)
    from src.models.embeddings import EmbeddingGenerator, build_item_feature_matrix, save_embeddings
    from src.models.two_tower import TwoTowerModel

    item_feats_path = Path("data/features/item_features.parquet")
    if not item_feats_path.exists():
        item_feats_path = Path("data/datasets/processed/movies.parquet")

    item_df = pd.read_parquet(item_feats_path)
    item_ids = item_df["item_id"].tolist()
    feature_matrix = build_item_feature_matrix(item_df)

    checkpoint_path = Path("models/checkpoints/two_tower_best.pt")
    if not checkpoint_path.exists():
        log.warning("Checkpoint not found — creating random embeddings for demonstration")
        import numpy as np
        embeddings = np.random.randn(len(item_ids), 128).astype("float32")
        embedding_dir = Path("data/embeddings")
        embedding_dir.mkdir(parents=True, exist_ok=True)
        save_embeddings(embeddings, item_ids, embedding_dir / "item_embeddings.npy", embedding_dir / "item_ids.parquet")
        return len(item_ids)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    checkpoint = torch.load(checkpoint_path, map_location=device)

    cfg = checkpoint.get("config", {})
    model = TwoTowerModel(
        user_feature_dim=cfg.get("user_feature_dim", 32),
        item_feature_dim=feature_matrix.shape[1],
        embedding_dim=cfg.get("embedding_dim", 128),
        hidden_dims=cfg.get("hidden_dims", [512, 256]),
    ).to(device)
    model.load_state_dict(checkpoint["model_state_dict"])

    gen = EmbeddingGenerator(model, device=device, batch_size=512)
    embeddings = gen.generate_item_embeddings(feature_matrix)

    embedding_dir = Path("data/embeddings")
    embedding_dir.mkdir(parents=True, exist_ok=True)
    save_embeddings(
        embeddings, item_ids,
        embedding_dir / "item_embeddings.npy",
        embedding_dir / "item_ids.parquet",
    )
    log.info("Generated item embeddings: shape=%s", embeddings.shape)
    context["ti"].xcom_push(key="item_count", value=len(item_ids))
    return len(item_ids)


def generate_user_embeddings(**context) -> int:
    """Generate and save user embeddings."""
    import sys
    sys.path.insert(0, "/app")
    import torch, pandas as pd
    from pathlib import Path
    import numpy as np
    import logging

    log = logging.getLogger(__name__)
    from src.models.embeddings import EmbeddingGenerator, build_user_feature_matrix, save_embeddings
    from src.models.two_tower import TwoTowerModel

    user_feats_path = Path("data/features/user_features.parquet")
    if not user_feats_path.exists():
        user_feats_path = Path("data/datasets/processed/users.parquet")

    user_df = pd.read_parquet(user_feats_path)
    user_ids = user_df["user_id"].tolist()
    feature_matrix = build_user_feature_matrix(user_df)

    checkpoint_path = Path("models/checkpoints/two_tower_best.pt")
    if not checkpoint_path.exists():
        log.warning("Checkpoint not found — creating random embeddings for demonstration")
        embeddings = np.random.randn(len(user_ids), 128).astype("float32")
        embedding_dir = Path("data/embeddings")
        embedding_dir.mkdir(parents=True, exist_ok=True)
        save_embeddings(embeddings, user_ids, embedding_dir / "user_embeddings.npy", embedding_dir / "user_ids.parquet")
        return len(user_ids)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    checkpoint = torch.load(checkpoint_path, map_location=device)
    cfg = checkpoint.get("config", {})

    model = TwoTowerModel(
        user_feature_dim=feature_matrix.shape[1],
        item_feature_dim=cfg.get("item_feature_dim", 32),
        embedding_dim=cfg.get("embedding_dim", 128),
        hidden_dims=cfg.get("hidden_dims", [512, 256]),
    ).to(device)
    model.load_state_dict(checkpoint["model_state_dict"])

    gen = EmbeddingGenerator(model, device=device, batch_size=512)
    embeddings = gen.generate_user_embeddings(feature_matrix)

    embedding_dir = Path("data/embeddings")
    save_embeddings(
        embeddings, user_ids,
        embedding_dir / "user_embeddings.npy",
        embedding_dir / "user_ids.parquet",
    )
    log.info("Generated user embeddings: shape=%s", embeddings.shape)
    context["ti"].xcom_push(key="user_count", value=len(user_ids))
    return len(user_ids)


def rebuild_faiss_index(**context) -> dict:
    """Rebuild the FAISS ANN index from fresh item embeddings."""
    import sys
    sys.path.insert(0, "/app")
    from pathlib import Path
    import logging

    log = logging.getLogger(__name__)
    from src.vector_search.faiss_index import build_index_from_embeddings

    embedding_path = Path("data/embeddings/item_embeddings.npy")
    id_map_path = Path("data/embeddings/item_ids.parquet")
    index_path = Path("models/faiss/item_index")
    index_path.mkdir(parents=True, exist_ok=True)

    stats = build_index_from_embeddings(
        embedding_path=str(embedding_path),
        id_map_path=str(id_map_path),
        index_path=str(index_path),
        index_type="hnsw",
    )
    log.info("FAISS index rebuilt: %s", stats)
    return stats


def push_embeddings_to_redis(**context) -> dict:
    """Push user embeddings into Redis for low-latency serving."""
    import sys
    sys.path.insert(0, "/app")
    import numpy as np, pandas as pd
    from pathlib import Path
    import logging

    log = logging.getLogger(__name__)

    try:
        from src.features.feature_store import FeatureStoreClient
        client = FeatureStoreClient()

        user_embs = np.load("data/embeddings/user_embeddings.npy")
        user_ids_df = pd.read_parquet("data/embeddings/user_ids.parquet")
        user_ids = user_ids_df["user_id"].tolist()

        written = 0
        for uid, emb in zip(user_ids, user_embs):
            client.update_user_embedding(str(uid), emb.tolist())
            written += 1

        log.info("Pushed %d user embeddings to Redis", written)
        return {"written": written}
    except Exception as exc:
        log.warning("Redis push failed: %s", exc)
        return {"written": 0, "error": str(exc)}


with DAG(
    dag_id="embedding_generation_pipeline",
    description="Daily embedding generation and FAISS index rebuild",
    default_args=default_args,
    start_date=datetime(2024, 1, 1),
    schedule_interval="@daily",
    catchup=False,
    max_active_runs=1,
    tags=["embeddings", "faiss", "daily", "streammind"],
) as dag:

    start = EmptyOperator(task_id="start")

    load_model = PythonOperator(
        task_id="load_best_model",
        python_callable=load_best_model,
    )

    item_embs = PythonOperator(
        task_id="generate_item_embeddings",
        python_callable=generate_item_embeddings,
    )

    user_embs = PythonOperator(
        task_id="generate_user_embeddings",
        python_callable=generate_user_embeddings,
    )

    rebuild_index = PythonOperator(
        task_id="rebuild_faiss_index",
        python_callable=rebuild_faiss_index,
    )

    push_redis = PythonOperator(
        task_id="push_embeddings_to_redis",
        python_callable=push_embeddings_to_redis,
    )

    end = EmptyOperator(task_id="end")

    start >> load_model >> [item_embs, user_embs] >> rebuild_index >> push_redis >> end
