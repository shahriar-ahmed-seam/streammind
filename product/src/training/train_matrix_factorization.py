"""
Training script for Matrix Factorization (BPR objective).
Generates user/item embeddings stored for FAISS indexing.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import mlflow
import mlflow.pytorch
import numpy as np
import pandas as pd
import torch
import torch.optim as optim
from torch.utils.data import DataLoader, Dataset

from src.models.matrix_factorization import MatrixFactorization
from src.models.embeddings import save_embeddings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

PROCESSED_DIR = Path("data/datasets/processed")
MODEL_DIR = Path("models")
EMBEDDING_DIR = Path("data/embeddings/mf")


class BPRDataset(Dataset):
    """
    Bayesian Personalized Ranking dataset.
    Each sample: (user_id, positive_item, negative_item)
    Negative is uniformly sampled from items the user hasn't interacted with.
    """

    def __init__(
        self,
        interactions: pd.DataFrame,
        num_items: int,
        user_id_to_idx: dict[str, int],
        item_id_to_idx: dict[str, int],
        n_negatives: int = 1,
    ) -> None:
        pos_df = interactions[interactions["label"] == 1].copy()
        self.users = pos_df["user_id"].map(user_id_to_idx).fillna(0).astype(int).values
        self.items = pos_df["movie_id"].map(item_id_to_idx).fillna(0).astype(int).values
        self.num_items = num_items
        self.n_neg = n_negatives

        # Build user→set of positive items for efficient negative sampling
        self.user_pos_items: dict[int, set] = {}
        for u, i in zip(self.users, self.items):
            self.user_pos_items.setdefault(int(u), set()).add(int(i))

    def __len__(self) -> int:
        return len(self.users)

    def __getitem__(self, idx: int) -> tuple:
        uid = int(self.users[idx])
        pos = int(self.items[idx])
        # Sample a true negative
        pos_set = self.user_pos_items.get(uid, set())
        while True:
            neg = np.random.randint(1, self.num_items + 1)
            if neg not in pos_set:
                break
        return (
            torch.tensor(uid, dtype=torch.long),
            torch.tensor(pos, dtype=torch.long),
            torch.tensor(neg, dtype=torch.long),
        )


def evaluate_hit_rate(
    model: MatrixFactorization,
    val_df: pd.DataFrame,
    user_id_to_idx: dict[str, int],
    item_id_to_idx: dict[str, int],
    device: torch.device,
    k: int = 10,
    sample_users: int = 200,
) -> float:
    """Compute Hit Rate@K on a random sample of val users."""
    model.eval()
    users_sample = val_df["user_id"].unique()
    if len(users_sample) > sample_users:
        users_sample = np.random.choice(users_sample, sample_users, replace=False)

    hits = 0
    for uid_str in users_sample:
        uid = user_id_to_idx.get(uid_str)
        if uid is None:
            continue
        uid_tensor = torch.tensor([uid], dtype=torch.long, device=device)
        with torch.no_grad():
            scores = model.predict_all_items(uid_tensor)  # (num_items,)
        top_k = set(scores.topk(k).indices.cpu().numpy() + 1)  # 1-indexed

        pos_items = val_df[val_df["user_id"] == uid_str]["movie_id"].map(
            lambda x: item_id_to_idx.get(x, 0)
        ).dropna().astype(int).tolist()

        if any(i in top_k for i in pos_items):
            hits += 1

    return hits / max(1, len(users_sample))


def train(
    embedding_dim: int = 128,
    lr: float = 1e-3,
    weight_decay: float = 1e-4,
    reg_lambda: float = 1e-5,
    batch_size: int = 1024,
    num_epochs: int = 20,
    early_stopping_patience: int = 4,
    device_str: str = "auto",
) -> Path:
    device = torch.device(
        "cuda" if (device_str == "auto" and torch.cuda.is_available()) else
        device_str if device_str != "auto" else "cpu"
    )
    logger.info("Training MF on device: %s", device)

    train_df = pd.read_parquet(PROCESSED_DIR / "train.parquet")
    val_df = pd.read_parquet(PROCESSED_DIR / "val.parquet")
    movies_df = pd.read_parquet(PROCESSED_DIR / "movies.parquet")
    users_df = pd.read_parquet(PROCESSED_DIR / "users.parquet")

    user_ids = sorted(users_df["user_id"].unique())
    item_ids = sorted(movies_df["movie_id"].unique())
    user_id_to_idx = {uid: i + 1 for i, uid in enumerate(user_ids)}
    item_id_to_idx = {iid: i + 1 for i, iid in enumerate(item_ids)}

    num_users = len(user_ids)
    num_items = len(item_ids)

    dataset = BPRDataset(train_df, num_items, user_id_to_idx, item_id_to_idx)
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=True, num_workers=2)

    model = MatrixFactorization(num_users, num_items, embedding_dim).to(device)
    optimizer = optim.Adam(model.parameters(), lr=lr, weight_decay=weight_decay)
    scheduler = optim.lr_scheduler.StepLR(optimizer, step_size=5, gamma=0.5)

    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000"))
    mlflow.set_experiment(os.getenv("MLFLOW_EXPERIMENT_NAME", "streammind-recommendations"))

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    best_path = MODEL_DIR / "matrix_factorization_best.pt"

    with mlflow.start_run(run_name="mf_bpr_training"):
        mlflow.log_params({
            "model": "MatrixFactorization",
            "embedding_dim": embedding_dim,
            "lr": lr,
            "batch_size": batch_size,
            "num_epochs": num_epochs,
            "num_users": num_users,
            "num_items": num_items,
        })

        best_hr = 0.0
        patience_counter = 0

        for epoch in range(1, num_epochs + 1):
            model.train()
            total_loss = 0.0
            for u, pos, neg in loader:
                u, pos, neg = u.to(device), pos.to(device), neg.to(device)
                optimizer.zero_grad()
                loss = model.bpr_loss(u, pos, neg, reg_lambda=reg_lambda)
                loss.backward()
                optimizer.step()
                total_loss += loss.item()

            scheduler.step()
            avg_loss = total_loss / len(loader)

            hr = evaluate_hit_rate(model, val_df, user_id_to_idx, item_id_to_idx, device)
            logger.info("Epoch %d/%d | loss=%.4f | HR@10=%.4f", epoch, num_epochs, avg_loss, hr)

            mlflow.log_metrics({"train_loss": avg_loss, "hit_rate_at_10": hr}, step=epoch)

            if hr > best_hr:
                best_hr = hr
                torch.save(model.state_dict(), best_path)
                patience_counter = 0
            else:
                patience_counter += 1
                if patience_counter >= early_stopping_patience:
                    logger.info("Early stopping at epoch %d", epoch)
                    break

        # Save embeddings
        logger.info("Extracting and saving embeddings…")
        model.load_state_dict(torch.load(best_path, map_location=device, weights_only=True))
        model.eval()

        with torch.no_grad():
            item_embs = model.get_item_embeddings().cpu().numpy()
            user_embs = model.get_user_embeddings().cpu().numpy()

        item_id_map = {i + 1: iid for i, iid in enumerate(item_ids)}
        user_id_map = {i + 1: uid for i, uid in enumerate(user_ids)}

        EMBEDDING_DIR.mkdir(parents=True, exist_ok=True)
        save_embeddings(item_embs, item_id_map, EMBEDDING_DIR, prefix="item")
        save_embeddings(user_embs, user_id_map, EMBEDDING_DIR, prefix="user")

        mlflow.log_metric("best_hit_rate_at_10", best_hr)
        mlflow.log_artifact(str(best_path))
        logger.info("MF training complete. Best HR@10: %.4f", best_hr)

    return best_path


if __name__ == "__main__":
    train()
