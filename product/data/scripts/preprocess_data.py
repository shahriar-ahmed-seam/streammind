"""
Preprocess raw MovieLens 1M data into clean Parquet files
ready for training and feature engineering.

Outputs:
  data/datasets/processed/
    ├── users.parquet
    ├── movies.parquet
    ├── ratings.parquet
    └── interactions.parquet   (enriched, train/val/test split)
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

RAW_DIR = Path(__file__).parent.parent / "datasets" / "raw" / "ml-1m"
PROCESSED_DIR = Path(__file__).parent.parent / "datasets" / "processed"

# MovieLens occupation codes
OCCUPATIONS = {
    0: "other", 1: "academic/educator", 2: "artist", 3: "clerical/admin",
    4: "college/grad student", 5: "customer service", 6: "doctor/health care",
    7: "executive/managerial", 8: "farmer", 9: "homemaker", 10: "K-12 student",
    11: "lawyer", 12: "programmer", 13: "retired", 14: "sales/marketing",
    15: "scientist", 16: "self-employed", 17: "technician/engineer",
    18: "tradesman/craftsman", 19: "unemployed", 20: "writer",
}

AGE_GROUPS = {1: "Under 18", 18: "18-24", 25: "25-34", 35: "35-44",
              45: "45-49", 50: "50-55", 56: "56+"}


def load_users(raw_dir: Path) -> pd.DataFrame:
    """Load and clean users.dat."""
    df = pd.read_csv(
        raw_dir / "users.dat",
        sep="::",
        engine="python",
        names=["user_id", "gender", "age", "occupation", "zip_code"],
        encoding="latin-1",
    )
    df["user_id"] = df["user_id"].astype(str)
    df["occupation_label"] = df["occupation"].map(OCCUPATIONS)
    df["age_group"] = df["age"].map(AGE_GROUPS)
    logger.info("Loaded %d users", len(df))
    return df


def load_movies(raw_dir: Path) -> pd.DataFrame:
    """Load and clean movies.dat. Extract year from title."""
    df = pd.read_csv(
        raw_dir / "movies.dat",
        sep="::",
        engine="python",
        names=["movie_id", "title", "genres"],
        encoding="latin-1",
    )
    df["movie_id"] = df["movie_id"].astype(str)

    # Extract release year from title
    df["year"] = df["title"].str.extract(r"\((\d{4})\)$").astype("Int64")
    df["title_clean"] = df["title"].str.replace(r"\s*\(\d{4}\)$", "", regex=True).str.strip()

    # Explode genres into list
    df["genres_list"] = df["genres"].str.split("|")
    df["genre_count"] = df["genres_list"].apply(len)

    logger.info("Loaded %d movies", len(df))
    return df


def load_ratings(raw_dir: Path) -> pd.DataFrame:
    """Load and clean ratings.dat."""
    df = pd.read_csv(
        raw_dir / "ratings.dat",
        sep="::",
        engine="python",
        names=["user_id", "movie_id", "rating", "timestamp"],
        encoding="latin-1",
    )
    df["user_id"] = df["user_id"].astype(str)
    df["movie_id"] = df["movie_id"].astype(str)
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s")
    df["rating"] = df["rating"].astype(float)

    logger.info("Loaded %d ratings", len(df))
    return df


def engineer_interaction_features(
    ratings: pd.DataFrame, movies: pd.DataFrame, users: pd.DataFrame
) -> pd.DataFrame:
    """
    Create an enriched interaction DataFrame suitable for:
    - Training the ranking model
    - Generating user/item features for the feature store
    """
    df = ratings.copy()

    # ── User-level aggregate features ──────────────────────────────
    user_stats = df.groupby("user_id").agg(
        user_watch_count=("movie_id", "count"),
        user_avg_rating=("rating", "mean"),
        user_rating_std=("rating", "std"),
        user_first_watch=("timestamp", "min"),
        user_last_watch=("timestamp", "max"),
    ).reset_index()
    user_stats["user_rating_std"] = user_stats["user_rating_std"].fillna(0.0)

    # ── Item-level aggregate features ──────────────────────────────
    item_stats = df.groupby("movie_id").agg(
        movie_watch_count=("user_id", "count"),
        movie_avg_rating=("rating", "mean"),
        movie_rating_std=("rating", "std"),
    ).reset_index()

    # ── Popularity score (log-normalized) ──────────────────────────
    item_stats["popularity_score"] = np.log1p(item_stats["movie_watch_count"])
    max_pop = item_stats["popularity_score"].max()
    item_stats["popularity_score"] = item_stats["popularity_score"] / max_pop

    # ── Merge enriched features ─────────────────────────────────────
    df = df.merge(user_stats, on="user_id", how="left")
    df = df.merge(item_stats, on="movie_id", how="left")
    df = df.merge(movies[["movie_id", "year", "genres_list", "genre_count"]], on="movie_id", how="left")

    # ── Derived features ────────────────────────────────────────────
    # Implicit positive label: rating >= 4 → click/like signal
    df["label"] = (df["rating"] >= 4.0).astype(int)

    # Recency score — newer interactions get higher weight
    df["days_since_watch"] = (df["timestamp"].max() - df["timestamp"]).dt.days
    max_days = df["days_since_watch"].max()
    df["recency_score"] = 1.0 - (df["days_since_watch"] / max_days)

    # Hour of day / day of week
    df["hour_of_day"] = df["timestamp"].dt.hour
    df["day_of_week"] = df["timestamp"].dt.dayofweek

    logger.info("Engineered interaction features; shape=%s", df.shape)
    return df


def train_val_test_split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Temporal split: train on older 70%, val on next 15%, test on newest 15%.
    This simulates a realistic production train/evaluate scenario.
    """
    df_sorted = df.sort_values("timestamp")
    n = len(df_sorted)
    train_end = int(n * 0.70)
    val_end = int(n * 0.85)

    train = df_sorted.iloc[:train_end].copy()
    val = df_sorted.iloc[train_end:val_end].copy()
    test = df_sorted.iloc[val_end:].copy()

    logger.info(
        "Split: train=%d | val=%d | test=%d",
        len(train), len(val), len(test)
    )
    return train, val, test


def build_genre_user_profiles(interactions: pd.DataFrame) -> pd.DataFrame:
    """Compute per-user genre preference vector for feature store."""
    # Explode genre lists
    exploded = interactions.explode("genres_list").rename(columns={"genres_list": "genre"})
    exploded = exploded.dropna(subset=["genre"])

    # Weighted count: positive interactions count more
    exploded["weight"] = np.where(exploded["label"] == 1, 2.0, 1.0)

    genre_profile = (
        exploded.groupby(["user_id", "genre"])["weight"]
        .sum()
        .reset_index()
        .rename(columns={"weight": "genre_score"})
    )

    # Pivot to wide format
    genre_pivot = genre_profile.pivot(
        index="user_id", columns="genre", values="genre_score"
    ).fillna(0.0)
    genre_pivot.columns = [f"genre_pref_{g.replace('-', '_').replace(' ', '_').lower()}"
                           for g in genre_pivot.columns]
    genre_pivot = genre_pivot.reset_index()

    logger.info("Genre profiles shape: %s", genre_pivot.shape)
    return genre_pivot


def main() -> None:
    logger.info("=== StreamMind Ultra – Data Preprocessing ===")
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    # ── Load raw data ─────────────────────────────────────────────
    users = load_users(RAW_DIR)
    movies = load_movies(RAW_DIR)
    ratings = load_ratings(RAW_DIR)

    # ── Engineer features ─────────────────────────────────────────
    interactions = engineer_interaction_features(ratings, movies, users)
    train, val, test = train_val_test_split(interactions)
    genre_profiles = build_genre_user_profiles(interactions)

    # ── Save Parquet ──────────────────────────────────────────────
    users.to_parquet(PROCESSED_DIR / "users.parquet", index=False)
    movies.to_parquet(PROCESSED_DIR / "movies.parquet", index=False)
    ratings.to_parquet(PROCESSED_DIR / "ratings.parquet", index=False)
    interactions.to_parquet(PROCESSED_DIR / "interactions.parquet", index=False)
    train.to_parquet(PROCESSED_DIR / "train.parquet", index=False)
    val.to_parquet(PROCESSED_DIR / "val.parquet", index=False)
    test.to_parquet(PROCESSED_DIR / "test.parquet", index=False)
    genre_profiles.to_parquet(PROCESSED_DIR / "user_genre_profiles.parquet", index=False)

    # ── Summary stats ─────────────────────────────────────────────
    logger.info("=== Preprocessing complete ===")
    logger.info("  Users:        %d", len(users))
    logger.info("  Movies:       %d", len(movies))
    logger.info("  Interactions: %d", len(interactions))
    logger.info("  Train:        %d", len(train))
    logger.info("  Val:          %d", len(val))
    logger.info("  Test:         %d", len(test))
    logger.info("  Saved to:     %s", PROCESSED_DIR)


if __name__ == "__main__":
    main()
