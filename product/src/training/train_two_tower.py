"""
Training script for the Two-Tower retrieval model.

Logged to MLflow:
  - training/validation loss per epoch
  - Recall@10, Recall@50
  - best model checkpoint
  - hyperparameters
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

import mlflow
import mlflow.pytorch
import numpy as np
import pandas as pd
import torch
import torch.optim as optim
from torch.utils.data import DataLoader, Dataset

from src.models.two_tower import TwoTowerModel
from src.models.embeddings import (
    EmbeddingGenerator,
    build_item_feature_matrix,
    build_user_feature_matrix,
    save_embeddings,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

PROCESSED_DIR = Path("data/datasets/processed")
MODEL_DIR = Path("models")
EMBEDDING_DIR = Path("data/embeddings")


# ── Dataset ───────────────────────────────────────────────────────────────────

class TwoTowerDataset(Dataset):
    """
    Dataset for in-batch negative training.
    Each sample: (user_id, user_feats, item_id, item_feats)
    Positive pairs are real (user, movie) interactions.
    """

    def __init__(
        self,
        interactions: pd.DataFrame,
        user_feature_matrix: np.ndarray,
        item_feature_matrix: np.ndarray,
        user_id_to_idx: dict[str, int],
        item_id_to_idx: dict[str, int],
        label_col: str = "label",
    ) -> None:
        # Filter to positive interactions only (label=1)
        pos_df = interactions[interactions[label_col] == 1].reset_index(drop=True)
        self.user_ids = pos_df["user_id"].map(user_id_to_idx).fillna(0).astype(int).values
        self.item_ids = pos_df["movie_id"].map(item_id_to_idx).fillna(0).astype(int).values
        self.user_feats = user_feature_matrix
        self.item_feats = item_feature_matrix

    def __len__(self) -> int:
        return len(self.user_ids)

    def __getitem__(self, idx: int) -> tuple:
        uid = self.user_ids[idx]
        iid = self.item_ids[idx]
        return (
            torch.tensor(uid, dtype=torch.long),
            torch.tensor(self.user_feats[uid], dtype=torch.float32),
            torch.tensor(iid, dtype=torch.long),
            torch.tensor(self.item_feats[iid], dtype=torch.float32),
        )


# ── Training Loop ─────────────────────────────────────────────────────────────

def train_epoch(
    model: TwoTowerModel,
    loader: DataLoader,
    optimizer: optim.Optimizer,
    device: torch.device,
    scheduler: Optional[optim.lr_scheduler._LRScheduler] = None,
) -> float:
    model.train()
    total_loss = 0.0

    for user_ids, user_feats, item_ids, item_feats in loader:
        user_ids = user_ids.to(device)
        user_feats = user_feats.to(device)
        item_ids = item_ids.to(device)
        item_feats = item_feats.to(device)

        optimizer.zero_grad()
        user_emb, item_emb = model(user_ids, user_feats, item_ids, item_feats)
        loss = model.compute_loss(user_emb, item_emb)
        loss.backward()

        # Gradient clipping for training stability
        torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
        optimizer.step()
        if scheduler:
            scheduler.step()

        total_loss += loss.item()

    return total_loss / len(loader)


@torch.no_grad()
def evaluate(
    model: TwoTowerModel,
    loader: DataLoader,
    device: torch.device,
) -> dict[str, float]:
    model.eval()
    total_loss = 0.0
    recall_at_10 = 0.0
    recall_at_50 = 0.0
    n_batches = 0

    for user_ids, user_feats, item_ids, item_feats in loader:
        user_ids = user_ids.to(device)
        user_feats = user_feats.to(device)
        item_ids = item_ids.to(device)
        item_feats = item_feats.to(device)

        user_emb, item_emb = model(user_ids, user_feats, item_ids, item_feats)
        loss = model.compute_loss(user_emb, item_emb)
        r10 = model.compute_recall_at_k(user_emb, item_emb, k=10)
        r50 = model.compute_recall_at_k(user_emb, item_emb, k=50)

        total_loss += loss.item()
        recall_at_10 += r10
        recall_at_50 += r50
        n_batches += 1

    return {
        "val_loss": total_loss / n_batches,
        "recall@10": recall_at_10 / n_batches,
        "recall@50": recall_at_50 / n_batches,
    }


def train(
    embedding_dim: int = 64,
    output_dim: int = 128,
    hidden_dims: Optional[list[int]] = None,
    dropout: float = 0.2,
    temperature: float = 0.07,
    lr: float = 1e-3,
    weight_decay: float = 1e-5,
    batch_size: int = 256,
    num_epochs: int = 30,
    early_stopping_patience: int = 5,
    device_str: str = "auto",
) -> Path:
    """
    Full training run for the Two-Tower model.

    Returns:
        Path to saved model checkpoint.
    """
    if hidden_dims is None:
        hidden_dims = [512, 256]

    device = torch.device(
        "cuda" if (device_str == "auto" and torch.cuda.is_available()) else
        device_str if device_str != "auto" else "cpu"
    )
    logger.info("Training on device: %s", device)

    # ── Load data ─────────────────────────────────────────────────────
    logger.info("Loading processed data…")
    train_df = pd.read_parquet(PROCESSED_DIR / "train.parquet")
    val_df = pd.read_parquet(PROCESSED_DIR / "val.parquet")
    movies_df = pd.read_parquet(PROCESSED_DIR / "movies.parquet")
    users_df = pd.read_parquet(PROCESSED_DIR / "users.parquet")
    genre_prefs = pd.read_parquet(PROCESSED_DIR / "user_genre_profiles.parquet")

    # Merge user-genre profiles
    users_enriched = users_df.merge(genre_prefs, on="user_id", how="left")
    genre_pref_cols = [c for c in genre_prefs.columns if c.startswith("genre_pref_")]
    genre_cols = []  # item genre one-hot (to be derived from genres_list)

    # ── Build feature matrices ─────────────────────────────────────────
    item_model_ids, item_feat_matrix, item_id_map = build_item_feature_matrix(movies_df, genre_cols)
    user_model_ids, user_feat_matrix, user_id_map = build_user_feature_matrix(users_enriched, genre_pref_cols)

    user_id_to_idx = {v: k for k, v in user_id_map.items()}
    item_id_to_idx = {v: k for k, v in item_id_map.items()}

    item_feature_dim = item_feat_matrix.shape[1]
    user_feature_dim = user_feat_matrix.shape[1]
    num_users = len(user_id_map)
    num_items = len(item_id_map)

    train_dataset = TwoTowerDataset(train_df, user_feat_matrix, item_feat_matrix, user_id_to_idx, item_id_to_idx)
    val_dataset = TwoTowerDataset(val_df, user_feat_matrix, item_feat_matrix, user_id_to_idx, item_id_to_idx)

    train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True, num_workers=2, pin_memory=True)
    val_loader = DataLoader(val_dataset, batch_size=batch_size, shuffle=False, num_workers=2)

    # ── Model ─────────────────────────────────────────────────────────
    model = TwoTowerModel(
        num_users=num_users,
        num_items=num_items,
        user_feature_dim=user_feature_dim,
        item_feature_dim=item_feature_dim,
        embedding_dim=embedding_dim,
        output_dim=output_dim,
        hidden_dims=hidden_dims,
        dropout=dropout,
        temperature=temperature,
    ).to(device)

    optimizer = optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    scheduler = optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=num_epochs)

    # ── MLflow tracking ───────────────────────────────────────────────
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000"))
    mlflow.set_experiment(os.getenv("MLFLOW_EXPERIMENT_NAME", "streammind-recommendations"))

    with mlflow.start_run(run_name="two_tower_training"):
        mlflow.log_params({
            "model": "TwoTower",
            "embedding_dim": embedding_dim,
            "output_dim": output_dim,
            "hidden_dims": str(hidden_dims),
            "dropout": dropout,
            "temperature": temperature,
            "lr": lr,
            "weight_decay": weight_decay,
            "batch_size": batch_size,
            "num_epochs": num_epochs,
            "num_users": num_users,
            "num_items": num_items,
            "user_feature_dim": user_feature_dim,
            "item_feature_dim": item_feature_dim,
            "train_size": len(train_dataset),
            "val_size": len(val_dataset),
        })

        best_recall = 0.0
        best_model_path = MODEL_DIR / "two_tower_best.pt"
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        patience_counter = 0

        for epoch in range(1, num_epochs + 1):
            train_loss = train_epoch(model, train_loader, optimizer, device, scheduler)
            val_metrics = evaluate(model, val_loader, device)

            logger.info(
                "Epoch %d/%d | train_loss=%.4f | val_loss=%.4f | R@10=%.4f | R@50=%.4f",
                epoch, num_epochs,
                train_loss, val_metrics["val_loss"],
                val_metrics["recall@10"], val_metrics["recall@50"],
            )

            mlflow.log_metrics({
                "train_loss": train_loss,
                **val_metrics,
                "lr": scheduler.get_last_lr()[0],
            }, step=epoch)

            if val_metrics["recall@10"] > best_recall:
                best_recall = val_metrics["recall@10"]
                torch.save(model.state_dict(), best_model_path)
                patience_counter = 0
                logger.info("  → New best Recall@10: %.4f — saved checkpoint", best_recall)
            else:
                patience_counter += 1
                if patience_counter >= early_stopping_patience:
                    logger.info("Early stopping triggered at epoch %d", epoch)
                    break

        # ── Generate and save embeddings ──────────────────────────────
        logger.info("Generating embeddings from best checkpoint…")
        model.load_state_dict(torch.load(best_model_path, map_location=device, weights_only=True))
        generator = EmbeddingGenerator(model, device=device)

        item_embs = generator.generate_item_embeddings(item_model_ids, item_feat_matrix)
        user_embs = generator.generate_user_embeddings(user_model_ids, user_feat_matrix)

        save_embeddings(item_embs, item_id_map, EMBEDDING_DIR, prefix="item")
        save_embeddings(user_embs, user_id_map, EMBEDDING_DIR, prefix="user")

        mlflow.log_metric("best_recall_at_10", best_recall)
        mlflow.log_artifact(str(best_model_path))
        mlflow.pytorch.log_model(model, "two_tower_model")

        logger.info("Training complete. Best Recall@10: %.4f", best_recall)

    return best_model_path


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Train Two-Tower Model")
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--output-dim", type=int, default=128)
    parser.add_argument("--device", default="auto")
    args = parser.parse_args()

    train(
        num_epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        output_dim=args.output_dim,
        device_str=args.device,
    )
