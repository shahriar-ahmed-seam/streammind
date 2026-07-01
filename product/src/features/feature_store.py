"""
Feature Store client – unified interface for online and offline feature retrieval.

Online store (Redis):
  - Low-latency (<5ms) feature lookup during serving
  - Updated by Kafka consumer on each event

Offline store (Feast + Parquet):
  - Historical features for training
  - Materialized periodically by Airflow pipelines
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Optional

import numpy as np
import redis

logger = logging.getLogger(__name__)

# ── Feature Schema ─────────────────────────────────────────────────────────────

USER_FEATURES = [
    "user_watch_count_7d",
    "user_avg_rating_30d",
    "user_last_active_ts",
    "user_genre_embedding",      # JSON-serialized list
    "user_click_count_24h",
    "user_session_length",
]

ITEM_FEATURES = [
    "movie_watch_count_7d",
    "movie_click_rate_24h",
    "movie_popularity_score",
    "movie_avg_rating",
    "movie_trending_score",
]


class FeatureStoreClient:
    """
    Manages read/write to the online feature store (Redis).

    Key schema:
      user:{user_id}:features  → Hash of user features
      item:{item_id}:features  → Hash of item features
      trending:movies          → Sorted set (score = trending score)
    """

    def __init__(
        self,
        redis_host: str = None,
        redis_port: int = 6379,
        redis_db: int = 0,
        default_ttl: int = 3600,
    ) -> None:
        self.redis_host = redis_host or os.getenv("REDIS_HOST", "localhost")
        self.redis_port = redis_port
        self.redis_db = redis_db
        self.default_ttl = default_ttl

        self._client: Optional[redis.Redis] = None

    @property
    def client(self) -> redis.Redis:
        if self._client is None:
            self._client = redis.Redis(
                host=self.redis_host,
                port=self.redis_port,
                db=self.redis_db,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5,
                retry_on_timeout=True,
            )
        return self._client

    def ping(self) -> bool:
        try:
            return self.client.ping()
        except redis.ConnectionError:
            return False

    # ── User Features ──────────────────────────────────────────────────────────

    def get_user_features(self, user_id: str) -> dict[str, Any]:
        """Retrieve all features for a user from online store."""
        key = f"user:{user_id}:features"
        data = self.client.hgetall(key)
        if not data:
            return self._default_user_features()
        return self._deserialize(data)

    def set_user_features(
        self,
        user_id: str,
        features: dict[str, Any],
        ttl: Optional[int] = None,
    ) -> None:
        """Write user features to online store."""
        key = f"user:{user_id}:features"
        serialized = self._serialize(features)
        pipe = self.client.pipeline()
        pipe.hset(key, mapping=serialized)
        pipe.expire(key, ttl or self.default_ttl)
        pipe.execute()

    def increment_user_counter(
        self,
        user_id: str,
        field: str,
        amount: int = 1,
    ) -> int:
        """Atomically increment a user counter feature."""
        key = f"user:{user_id}:features"
        return self.client.hincrby(key, field, amount)

    def update_user_embedding(
        self,
        user_id: str,
        embedding: list[float],
        ttl: Optional[int] = None,
    ) -> None:
        """Store user embedding vector as JSON."""
        key = f"user:{user_id}:features"
        self.client.hset(key, "user_genre_embedding", json.dumps(embedding))
        self.client.expire(key, ttl or self.default_ttl)

    def get_user_embedding(self, user_id: str) -> Optional[np.ndarray]:
        """Retrieve user embedding vector."""
        key = f"user:{user_id}:features"
        raw = self.client.hget(key, "user_genre_embedding")
        if raw is None:
            return None
        return np.array(json.loads(raw), dtype=np.float32)

    # ── Item Features ──────────────────────────────────────────────────────────

    def get_item_features(self, item_id: str) -> dict[str, Any]:
        """Retrieve all features for an item from online store."""
        key = f"item:{item_id}:features"
        data = self.client.hgetall(key)
        if not data:
            return self._default_item_features()
        return self._deserialize(data)

    def set_item_features(
        self,
        item_id: str,
        features: dict[str, Any],
        ttl: Optional[int] = None,
    ) -> None:
        """Write item features to online store."""
        key = f"item:{item_id}:features"
        serialized = self._serialize(features)
        pipe = self.client.pipeline()
        pipe.hset(key, mapping=serialized)
        pipe.expire(key, ttl or self.default_ttl)
        pipe.execute()

    def increment_item_counter(
        self,
        item_id: str,
        field: str,
        amount: int = 1,
    ) -> int:
        """Atomically increment an item counter."""
        key = f"item:{item_id}:features"
        return self.client.hincrby(key, field, amount)

    # ── Recommendation Cache ───────────────────────────────────────────────────

    def get_cached_recommendations(self, user_id: str) -> Optional[list[str]]:
        """Get cached recommendation list for user."""
        key = f"recs:{user_id}"
        data = self.client.get(key)
        if data is None:
            return None
        return json.loads(data)

    def cache_recommendations(
        self,
        user_id: str,
        item_ids: list[str],
        ttl: int = 600,
    ) -> None:
        """Cache recommendation list for user."""
        key = f"recs:{user_id}"
        self.client.setex(key, ttl, json.dumps(item_ids))

    def invalidate_recommendations(self, user_id: str) -> None:
        """Invalidate cached recommendations when user acts."""
        self.client.delete(f"recs:{user_id}")

    # ── Trending Items ─────────────────────────────────────────────────────────

    def update_trending_score(
        self,
        item_id: str,
        increment: float = 1.0,
        decay_key: str = "trending:movies",
    ) -> None:
        """Increment item trending score (sorted set)."""
        self.client.zincrby(decay_key, increment, item_id)
        self.client.expire(decay_key, 86400)  # 24h TTL

    def get_trending_items(self, limit: int = 50) -> list[str]:
        """Get top trending item IDs sorted by score descending."""
        return self.client.zrevrange("trending:movies", 0, limit - 1)

    def reset_trending_scores(self) -> None:
        """Called daily to reset trending (handled by Airflow)."""
        self.client.delete("trending:movies")

    # ── Batch Operations ───────────────────────────────────────────────────────

    def mget_user_features(self, user_ids: list[str]) -> list[dict[str, Any]]:
        """Batch fetch user features."""
        pipe = self.client.pipeline()
        for uid in user_ids:
            pipe.hgetall(f"user:{uid}:features")
        results = pipe.execute()
        return [
            (self._deserialize(r) if r else self._default_user_features())
            for r in results
        ]

    def bulk_set_item_features(
        self,
        item_feature_map: dict[str, dict[str, Any]],
        ttl: int = 86400,
    ) -> None:
        """Batch write item features (for batch materialization)."""
        pipe = self.client.pipeline(transaction=False)
        for item_id, features in item_feature_map.items():
            key = f"item:{item_id}:features"
            pipe.hset(key, mapping=self._serialize(features))
            pipe.expire(key, ttl)
        pipe.execute()
        logger.info("Bulk set features for %d items", len(item_feature_map))

    # ── Helpers ────────────────────────────────────────────────────────────────

    @staticmethod
    def _serialize(features: dict[str, Any]) -> dict[str, str]:
        """Serialize feature values to strings for Redis hash storage."""
        out = {}
        for k, v in features.items():
            if isinstance(v, (list, dict)):
                out[k] = json.dumps(v)
            else:
                out[k] = str(v)
        return out

    @staticmethod
    def _deserialize(data: dict[str, str]) -> dict[str, Any]:
        """Attempt to deserialize numeric and JSON string values."""
        out = {}
        for k, v in data.items():
            try:
                out[k] = json.loads(v)
            except (json.JSONDecodeError, TypeError):
                try:
                    out[k] = float(v)
                except ValueError:
                    out[k] = v
        return out

    @staticmethod
    def _default_user_features() -> dict[str, Any]:
        return {
            "user_watch_count_7d": 0,
            "user_avg_rating_30d": 3.5,
            "user_click_count_24h": 0,
            "user_session_length": 0,
            "user_genre_embedding": [],
        }

    @staticmethod
    def _default_item_features() -> dict[str, Any]:
        return {
            "movie_watch_count_7d": 0,
            "movie_click_rate_24h": 0.0,
            "movie_popularity_score": 0.1,
            "movie_avg_rating": 3.5,
            "movie_trending_score": 0.0,
        }
