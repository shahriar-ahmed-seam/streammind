"""
Training script for the Stage 2 Ranking Model.

Builds feature matrix from:
  - candidate similarity scores (from Stage 1 embeddings)
  - item features (popularity, rating, recency)
  - user features (watch history, avg rating)
  - context features (temporal, genre affinity)

Trains LightGBM LambdaRank and optionally a Deep Neural Ranker.
"""

from __future__ import annotations

import logging
import math
import os
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import torch
import torch.optim as optim
from torch.utils.data import DataLoader, TensorDataset

from src.models.ranking_model import (
    LightGBMRanker,
    DeepNeuralRanker,
    NUM_RANKING_FEATURES,
)
from src.models.embeddings import load_embeddings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

PROCESSED_DIR = Path("data/datasets/processed")
EMBEDDING_DIR = Path("data/embeddings")
MODEL_DIR = Path("models")


# ── Feature Engineering ───────────────────────────────────────────────────────

def compute_user_item_similarity(
    user_id: str,
    item_id: str,
    user_emb_map: dict[str, np.ndarray],
    item_emb_map: dict[str, np.ndarray],
) -> float:
    """Cosine similarity between pre-computed embeddings."""
    u = user_emb_map.get(user_id)
    v = item_emb_map.get(item_id)
    if u is None or v is None:
        return 0.0
    return float(np.dot(u, v))


def cyclical_encode(value: float, period: float) -> tuple[float, float]:
    """Encode cyclical features (time of day, day of week)."""
    angle = 2 * math.pi * value / period
    return math.sin(angle), math.cos(angle)


def build_ranking_features(
    df: pd.DataFrame,
    user_emb_map: dict[str, np.ndarray],
    item_emb_map: dict[str, np.ndarray],
    movies_df: pd.DataFrame,
    users_df: pd.DataFrame,
) -> np.ndarray:
    """
    Construct the ranking feature matrix.

    Returns:
        X: (N, NUM_RANKING_FEATURES) float32 array
    """
    movie_stats = movies_df.set_index("movie_id")[
        ["popularity_score", "movie_avg_rating", "year"]
    ].to_dict(orient="index")

    user_stats = users_df.set_index("user_id")[
        ["user_watch_count", "user_avg_rating"]
    ].to_dict(orient="index")

    features = []
    max_year = 2023
    min_year = 1900

    for _, row in df.iterrows():
        uid = str(row["user_id"])
        iid = str(row["movie_id"])

        # ── Similarity feature ─────────────────────────────────────
        sim = compute_user_item_similarity(uid, iid, user_emb_map, item_emb_map)

        # ── Item features ──────────────────────────────────────────
        m = movie_stats.get(iid, {})
        popularity = float(m.get("popularity_score", 0.5))
        item_avg_rating = float(m.get("movie_avg_rating", 3.5)) / 5.0
        year = float(m.get("year", 2000) or 2000)
        item_recency = (year - min_year) / (max_year - min_year)
        item_genre_count = float(row.get("genre_count", 1)) / 5.0

        # ── User features ──────────────────────────────────────────
        u = user_stats.get(uid, {})
        user_avg_rating = float(u.get("user_avg_rating", 3.5)) / 5.0
        watch_count = float(u.get("user_watch_count", 1))
        user_watch_norm = min(1.0, math.log1p(watch_count) / math.log1p(5000))

        # ── Genre affinity ─────────────────────────────────────────
        # Approximate genre affinity as user_avg_rating * item_popularity
        genre_affinity = user_avg_rating * popularity

        # ── Temporal features (cyclical) ───────────────────────────
        hour = float(row.get("hour_of_day", 12))
        dow = float(row.get("day_of_week", 3))
        hour_sin, hour_cos = cyclical_encode(hour, 24)
        dow_sin, dow_cos = cyclical_encode(dow, 7)

        features.append([
            sim,
            popularity,
            item_avg_rating,
            item_recency,
            item_genre_count,
            user_avg_rating,
            user_watch_norm,
            genre_affinity,
            hour_sin,
            hour_cos,
            dow_sin,
            dow_cos,
        ])

    return np.array(features, dtype=np.float32)


def compute_query_groups(df: pd.DataFrame) -> np.ndarray:
    """
    For LambdaRank: compute number of items per query (user).
    LightGBM requires groups sorted by user_id.
    """
    return df.groupby("user_id")["movie_id"].count().values.astype(np.int32)


# ── Training ──────────────────────────────────────────────────────────────────

def train_lgbm_ranker(
    X_train: np.ndarray,
    y_train: np.ndarray,
    groups_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    groups_val: np.ndarray,
    save_path: Path,
) -> LightGBMRanker:
    ranker = LightGBMRanker()
    ranker.fit(X_train, y_train, groups_train, X_val, y_val, groups_val)
    ranker.save(str(save_path))

    fi = ranker.feature_importance()
    logger.info("Top-5 feature importances:")
    for feat, score in sorted(fi.items(), key=lambda x: -x[1])[:5]:
        logger.info("  %-35s %.2f", feat, score)

    return ranker


def train_dnn_ranker(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    save_path: Path,
    lr: float = 1e-3,
    batch_size: int = 1024,
    num_epochs: int = 20,
    device: str = "cpu",
) -> DeepNeuralRanker:
    dev = torch.device(device)
    model = DeepNeuralRanker(input_dim=NUM_RANKING_FEATURES).to(dev)
    optimizer = optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = optim.lr_scheduler.ReduceLROnPlateau(optimizer, patience=3, factor=0.5)

    train_ds = TensorDataset(
        torch.tensor(X_train, dtype=torch.float32),
        torch.tensor(y_train, dtype=torch.float32),
    )
    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True)

    X_val_t = torch.tensor(X_val, dtype=torch.float32, device=dev)
    y_val_t = torch.tensor(y_val, dtype=torch.float32, device=dev)

    best_val_loss = float("inf")
    best_state = None

    for epoch in range(1, num_epochs + 1):
        model.train()
        total_loss = 0.0
        for xb, yb in train_loader:
            xb, yb = xb.to(dev), yb.to(dev)
            preds = model(xb)
            loss = model.compute_loss(preds, yb)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            total_loss += loss.item()

        model.eval()
        with torch.no_grad():
            val_preds = model(X_val_t)
            val_loss = model.compute_loss(val_preds, y_val_t).item()

        scheduler.step(val_loss)
        logger.info("DNN Epoch %d/%d | train_loss=%.4f | val_loss=%.4f",
                    epoch, num_epochs, total_loss / len(train_loader), val_loss)

        if val_loss < best_val_loss:
            best_val_loss = val_loss
            best_state = {k: v.clone() for k, v in model.state_dict().items()}

    if best_state:
        model.load_state_dict(best_state)
    save_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), save_path)
    logger.info("DNN Ranker saved to %s", save_path)
    return model


def train(device_str: str = "cpu") -> None:
    logger.info("=== Stage 2 Ranking Model Training ===")

    # ── Load data ─────────────────────────────────────────────────
    train_df = pd.read_parquet(PROCESSED_DIR / "train.parquet")
    val_df = pd.read_parquet(PROCESSED_DIR / "val.parquet")
    movies_df = pd.read_parquet(PROCESSED_DIR / "movies.parquet")
    users_df = pd.read_parquet(PROCESSED_DIR / "users.parquet")

    # Compute user-level stats for feature engineering
    user_stats = train_df.groupby("user_id").agg(
        user_watch_count=("movie_id", "count"),
        user_avg_rating=("rating", "mean"),
    ).reset_index()
    users_enriched = users_df.merge(user_stats, on="user_id", how="left")

    # Merge movie stats into movies_df
    item_stats = train_df.groupby("movie_id").agg(
        movie_avg_rating=("rating", "mean"),
        movie_watch_count=("user_id", "count"),
    ).reset_index()
    item_stats["popularity_score"] = np.log1p(item_stats["movie_watch_count"])
    item_stats["popularity_score"] /= item_stats["popularity_score"].max()
    movies_enriched = movies_df.merge(item_stats, on="movie_id", how="left")

    # ── Load embeddings ───────────────────────────────────────────
    try:
        user_embs, user_map = load_embeddings(EMBEDDING_DIR, prefix="user")
        item_embs, item_map = load_embeddings(EMBEDDING_DIR, prefix="item")
        user_emb_map = {row["entity_id"]: user_embs[row["index"] - 1] for _, row in user_map.iterrows()}
        item_emb_map = {row["entity_id"]: item_embs[row["index"] - 1] for _, row in item_map.iterrows()}
        logger.info("Loaded pre-computed embeddings.")
    except FileNotFoundError:
        logger.warning("No embeddings found — using zero similarity. Train Two-Tower first.")
        user_emb_map = {}
        item_emb_map = {}

    # ── Build feature matrices ─────────────────────────────────────
    logger.info("Building ranking features for train set (%d rows)…", len(train_df))
    # Sort by user_id for LambdaRank groups
    train_sorted = train_df.sort_values("user_id").reset_index(drop=True)
    val_sorted = val_df.sort_values("user_id").reset_index(drop=True)

    X_train = build_ranking_features(train_sorted, user_emb_map, item_emb_map, movies_enriched, users_enriched)
    y_train = train_sorted["label"].values.astype(np.float32)
    groups_train = compute_query_groups(train_sorted)

    logger.info("Building ranking features for val set (%d rows)…", len(val_df))
    X_val = build_ranking_features(val_sorted, user_emb_map, item_emb_map, movies_enriched, users_enriched)
    y_val = val_sorted["label"].values.astype(np.float32)
    groups_val = compute_query_groups(val_sorted)

    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    # ── MLflow ────────────────────────────────────────────────────
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000"))
    mlflow.set_experiment(os.getenv("MLFLOW_EXPERIMENT_NAME", "streammind-recommendations"))

    with mlflow.start_run(run_name="ranking_model_training"):
        mlflow.log_params({
            "train_size": len(train_sorted),
            "val_size": len(val_sorted),
            "num_features": NUM_RANKING_FEATURES,
        })

        # ── LightGBM ─────────────────────────────────────────────
        lgbm_path = MODEL_DIR / "ranking_lgbm.lgb"
        ranker = train_lgbm_ranker(X_train, y_train, groups_train, X_val, y_val, groups_val, lgbm_path)
        val_preds_lgbm = ranker.predict(X_val)
        ndcg = _calc_ndcg_at_k(val_preds_lgbm, y_val, groups_val, k=10)
        mlflow.log_metric("lgbm_ndcg_at_10", ndcg)
        mlflow.log_artifact(str(lgbm_path))

        # ── DNN Ranker ────────────────────────────────────────────
        dnn_path = MODEL_DIR / "ranking_dnn.pt"
        train_dnn_ranker(X_train, y_train, X_val, y_val, dnn_path, device=device_str)
        mlflow.log_artifact(str(dnn_path))

        logger.info("Ranking model training complete. NDCG@10 (LGBM): %.4f", ndcg)


def _calc_ndcg_at_k(
    scores: np.ndarray,
    labels: np.ndarray,
    groups: np.ndarray,
    k: int = 10,
) -> float:
    """Simple NDCG@K calculation."""
    ndcgs = []
    idx = 0
    for g in groups:
        end = idx + g
        pred = scores[idx:end]
        true = labels[idx:end]
        idx = end

        order = np.argsort(-pred)[:k]
        gains = true[order]
        discounts = 1.0 / np.log2(np.arange(2, len(gains) + 2))
        dcg = np.sum(gains * discounts)

        ideal_order = np.argsort(-true)[:k]
        ideal_gains = true[ideal_order]
        idcg = np.sum(ideal_gains * discounts[:len(ideal_gains)])

        ndcgs.append(dcg / idcg if idcg > 0 else 0.0)

    return float(np.mean(ndcgs))


if __name__ == "__main__":
    train()
