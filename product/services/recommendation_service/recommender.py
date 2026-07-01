"""
Core recommendation engine – orchestrates the two-stage pipeline.

Stage 1: Candidate Generation via FAISS ANN search
Stage 2: Ranking via LightGBM/DNN Ranker
"""

from __future__ import annotations

import logging
import math
import os
import time
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd
import torch

from src.features.feature_store import FeatureStoreClient
from src.models.ranking_model import LightGBMRanker, DeepNeuralRanker, RANKING_FEATURES
from src.vector_search.faiss_index import FAISSIndex
from src.models.two_tower import TwoTowerModel
from src.experimentation.ab_testing import ABTestingEngine
from services.recommendation_service.schemas import MovieRecommendation

logger = logging.getLogger(__name__)

MODEL_DIR = Path(os.getenv("MODEL_DIR", "models"))
FAISS_INDEX_DIR = Path(os.getenv("FAISS_INDEX_PATH", "data/faiss"))
PROCESSED_DIR = Path("data/datasets/processed")
NUM_CANDIDATES = int(os.getenv("NUM_CANDIDATES", "500"))


class RecommendationEngine:
    """
    Two-stage recommendation engine.

    Stage 1 – Candidate Generation:
      - Retrieve user embedding from online feature store
      - Search FAISS index for top-N nearest movies
      - Fallback: popularity-based if user has no embedding

    Stage 2 – Ranking:
      - Build ranking feature matrix for candidates
      - Score with LightGBM or DNN ranker
      - Sort by predicted click probability
      - Apply deduplication and filters
    """

    def __init__(
        self,
        feature_store: FeatureStoreClient,
        ab_engine: ABTestingEngine,
        device: str = "cpu",
    ) -> None:
        self.feature_store = feature_store
        self.ab_engine = ab_engine
        self.device = device

        self.faiss_index: Optional[FAISSIndex] = None
        self.lgbm_ranker: Optional[LightGBMRanker] = None
        self.dnn_ranker: Optional[DeepNeuralRanker] = None
        self.movie_metadata: dict[str, dict] = {}
        self.models_loaded: bool = False

    async def initialize(self) -> None:
        """Load all models and indices asynchronously."""
        try:
            self._load_faiss_index()
            self._load_ranking_models()
            self._load_movie_metadata()
            self.models_loaded = True
            logger.info("RecommendationEngine initialized successfully")
        except Exception as e:
            logger.error("Failed to initialize RecommendationEngine: %s", e)
            # Degraded mode: still serve popularity-based recommendations

    def _load_faiss_index(self) -> None:
        """Load FAISS item index."""
        try:
            self.faiss_index = FAISSIndex(
                embedding_dim=int(os.getenv("EMBEDDING_DIM", "128")),
                index_type="HNSW",
            )
            self.faiss_index.load(FAISS_INDEX_DIR)
            logger.info("FAISS index loaded: %d items", self.faiss_index.index.ntotal)
        except FileNotFoundError:
            logger.warning("FAISS index not found — using popularity fallback")

    def _load_ranking_models(self) -> None:
        """Load ranking model(s)."""
        lgbm_path = MODEL_DIR / "ranking_lgbm.lgb"
        dnn_path = MODEL_DIR / "ranking_dnn.pt"

        if lgbm_path.exists():
            self.lgbm_ranker = LightGBMRanker(model_path=str(lgbm_path))
            logger.info("LightGBM ranker loaded")

        if dnn_path.exists():
            self.dnn_ranker = DeepNeuralRanker()
            state = torch.load(dnn_path, map_location=self.device, weights_only=True)
            self.dnn_ranker.load_state_dict(state)
            self.dnn_ranker.eval()
            logger.info("DNN ranker loaded")

    def _load_movie_metadata(self) -> None:
        """Load movie metadata for enriching recommendations."""
        try:
            movies_df = pd.read_parquet(PROCESSED_DIR / "movies.parquet")
            self.movie_metadata = movies_df.set_index("movie_id").to_dict(orient="index")
            logger.info("Loaded metadata for %d movies", len(self.movie_metadata))
        except FileNotFoundError:
            logger.warning("Movie metadata not found")

    async def recommend(
        self,
        user_id: str,
        limit: int = 20,
        context: dict[str, Any] = None,
        model_variant: str = "two_tower",
        exclude_watched: bool = True,
    ) -> tuple[list[MovieRecommendation], bool, dict]:
        """
        Full recommendation pipeline for a single user.

        Returns:
            (recommendations, cache_hit, stage_timings)
        """
        context = context or {}
        stage_times = {}

        # ── Check cache ────────────────────────────────────────────────
        cached = self.feature_store.get_cached_recommendations(user_id)
        if cached and len(cached) >= limit:
            movies = await self._build_recommendations(
                cached[:limit], user_id, scores=None
            )
            return movies, True, {}

        # ── Stage 1: Candidate Generation ──────────────────────────────
        t0 = time.perf_counter()
        candidates = await self._generate_candidates(user_id, model_variant)
        stage_times["candidate_gen"] = time.perf_counter() - t0

        if not candidates:
            # Ultimate fallback: trending items
            candidates = [(iid, 0.5) for iid in self.feature_store.get_trending_items(NUM_CANDIDATES)]

        # ── Stage 2: Ranking ────────────────────────────────────────────
        t0 = time.perf_counter()
        ranked = await self._rank_candidates(user_id, candidates, context, model_variant)
        stage_times["ranking"] = time.perf_counter() - t0

        # ── Post-processing ─────────────────────────────────────────────
        final_item_ids = [item_id for item_id, _ in ranked[:limit]]
        final_scores = {item_id: score for item_id, score in ranked[:limit]}

        # Cache result
        self.feature_store.cache_recommendations(user_id, final_item_ids)

        recommendations = await self._build_recommendations(
            final_item_ids, user_id, scores=final_scores
        )
        return recommendations, False, stage_times

    async def _generate_candidates(
        self,
        user_id: str,
        model_variant: str,
    ) -> list[tuple[str, float]]:
        """Stage 1: retrieve candidate items."""
        if self.faiss_index is None:
            return []

        # Get user embedding from feature store
        user_emb = self.feature_store.get_user_embedding(user_id)

        if user_emb is None:
            # Cold-start: use popularity-based candidates
            logger.debug("Cold-start user %s — using popularity candidates", user_id)
            trending = self.feature_store.get_trending_items(limit=NUM_CANDIDATES)
            return [(iid, 0.5) for iid in trending]

        # ANN search
        candidates = self.faiss_index.search(user_emb, top_k=NUM_CANDIDATES)
        return candidates

    async def _rank_candidates(
        self,
        user_id: str,
        candidates: list[tuple[str, float]],
        context: dict[str, Any],
        model_variant: str,
    ) -> list[tuple[str, float]]:
        """Stage 2: rank candidate items."""
        if not candidates:
            return []

        if self.lgbm_ranker is None and self.dnn_ranker is None:
            # No ranker loaded: use Stage 1 similarity scores
            return sorted(candidates, key=lambda x: -x[1])

        # Build feature matrix
        user_feats = self.feature_store.get_user_features(user_id)
        user_avg_rating = float(user_feats.get("user_avg_rating_30d", 3.5)) / 5.0
        user_watch_count = float(user_feats.get("user_watch_count_7d", 0))
        user_watch_norm = min(1.0, math.log1p(user_watch_count) / math.log1p(5000))

        hour = int(context.get("hour_of_day", 12))
        dow = int(context.get("day_of_week", 3))
        hour_sin = math.sin(2 * math.pi * hour / 24)
        hour_cos = math.cos(2 * math.pi * hour / 24)
        dow_sin = math.sin(2 * math.pi * dow / 7)
        dow_cos = math.cos(2 * math.pi * dow / 7)

        X = []
        for item_id, sim_score in candidates:
            item_feats = self.feature_store.get_item_features(item_id)
            meta = self.movie_metadata.get(item_id, {})
            year = float(meta.get("year") or 2000)
            item_recency = (year - 1900) / (2023 - 1900)

            row = [
                float(sim_score),
                float(item_feats.get("movie_popularity_score", 0.1)),
                float(item_feats.get("movie_avg_rating", 3.5)) / 5.0,
                item_recency,
                float(meta.get("genre_count", 1)) / 5.0,
                user_avg_rating,
                user_watch_norm,
                user_avg_rating * float(item_feats.get("movie_popularity_score", 0.1)),
                hour_sin, hour_cos, dow_sin, dow_cos,
            ]
            X.append(row)

        X_arr = np.array(X, dtype=np.float32)

        if model_variant == "hybrid" and self.lgbm_ranker and self.dnn_ranker:
            lgbm_scores = self.lgbm_ranker.predict(X_arr)
            X_t = torch.tensor(X_arr, device=self.device)
            with torch.no_grad():
                dnn_scores = self.dnn_ranker(X_t).cpu().numpy()
            scores = 0.6 * lgbm_scores + 0.4 * dnn_scores
        elif model_variant == "matrix_factorization" or not self.lgbm_ranker:
            # Use Stage 1 scores directly
            scores = np.array([s for _, s in candidates], dtype=np.float32)
        else:
            scores = self.lgbm_ranker.predict(X_arr)

        item_ids = [item_id for item_id, _ in candidates]
        ranked = sorted(zip(item_ids, scores.tolist()), key=lambda x: -x[1])
        return ranked

    async def _build_recommendations(
        self,
        item_ids: list[str],
        user_id: str,
        scores: Optional[dict[str, float]],
    ) -> list[MovieRecommendation]:
        """Enrich item IDs with metadata for the API response."""
        results = []
        for item_id in item_ids:
            meta = self.movie_metadata.get(item_id, {})
            item_feats = self.feature_store.get_item_features(item_id)
            score = scores.get(item_id, 0.5) if scores else 0.5
            # Normalize score to [0, 1]
            norm_score = float(min(1.0, max(0.0, score)))

            genres_list = meta.get("genres_list", [])
            if isinstance(genres_list, str):
                genres_list = genres_list.split("|")

            results.append(MovieRecommendation(
                movie_id=item_id,
                title=meta.get("title_clean", meta.get("title", f"Movie {item_id}")),
                genres=genres_list if isinstance(genres_list, list) else [],
                year=meta.get("year"),
                score=norm_score,
                popularity_score=float(item_feats.get("movie_popularity_score", 0.0)),
                avg_rating=float(item_feats.get("movie_avg_rating", 3.5)),
            ))
        return results

    async def enrich_movie_metadata(self, item_ids: list[str]) -> list[MovieRecommendation]:
        """Enrich a list of item IDs for trending responses."""
        return await self._build_recommendations(item_ids, "", scores=None)

    def cleanup(self) -> None:
        """Release resources on shutdown."""
        pass
