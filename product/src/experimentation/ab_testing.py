"""
A/B Testing Engine for StreamMind Ultra.

Supports:
  - Multiple concurrent experiments
  - Sticky assignment (same user always gets same variant)
  - Traffic splitting (configurable weights)
  - Event tracking (clicks, watches, ratings)
  - Statistical significance testing (t-test, chi-squared)
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Optional

import redis

logger = logging.getLogger(__name__)


@dataclass
class Experiment:
    name: str
    variants: list[str]
    traffic_split: list[float]
    status: str = "active"         # active | paused | concluded
    created_at: float = field(default_factory=time.time)

    def __post_init__(self):
        assert len(self.variants) == len(self.traffic_split), \
            "variants and traffic_split must have the same length"
        assert abs(sum(self.traffic_split) - 1.0) < 1e-6, \
            "traffic_split must sum to 1.0"

    def assign_variant(self, user_id: str) -> str:
        """
        Deterministic variant assignment using hash-based bucketing.

        Uses MD5(user_id + experiment_name) for:
          - Reproducibility (same user always gets same variant)
          - Uniform distribution across variants
          - Independence between experiments
        """
        hash_input = f"{user_id}:{self.name}".encode()
        hash_val = int(hashlib.md5(hash_input).hexdigest(), 16)
        bucket = (hash_val % 10000) / 10000.0  # [0, 1)

        cumulative = 0.0
        for variant, split in zip(self.variants, self.traffic_split):
            cumulative += split
            if bucket < cumulative:
                return variant

        return self.variants[-1]  # Safety fallback


class ABTestingEngine:
    """
    Manages multiple A/B experiments with Redis-backed metric tracking.

    Metric tracking:
      - Impressions per variant
      - Clicks per variant → CTR
      - Watches per variant → engagement rate
    """

    def __init__(
        self,
        redis_host: str = None,
        redis_port: int = 6379,
    ) -> None:
        self._experiments: dict[str, Experiment] = {}
        self._redis_host = redis_host or os.getenv("REDIS_HOST", "localhost")
        self._redis_port = redis_port
        self._redis: Optional[redis.Redis] = None

    @property
    def redis(self) -> redis.Redis:
        if self._redis is None:
            self._redis = redis.Redis(
                host=self._redis_host,
                port=self._redis_port,
                decode_responses=True,
                socket_connect_timeout=5,
            )
        return self._redis

    def register_experiment(
        self,
        name: str,
        variants: list[str],
        traffic_split: list[float],
    ) -> None:
        """Register a new experiment."""
        exp = Experiment(name=name, variants=variants, traffic_split=traffic_split)
        self._experiments[name] = exp
        logger.info(
            "Registered experiment '%s': variants=%s splits=%s",
            name, variants, traffic_split
        )

    def get_variant(self, user_id: str, experiment: str) -> str:
        """
        Get the assigned variant for a user in an experiment.

        Falls back to the first variant if experiment doesn't exist.
        """
        exp = self._experiments.get(experiment)
        if exp is None or exp.status != "active":
            return "control"

        variant = exp.assign_variant(user_id)

        # Track impression
        try:
            self.redis.hincrby(f"ab:{experiment}:{variant}", "impressions", 1)
        except redis.RedisError:
            pass

        return variant

    def track_event(
        self,
        user_id: str,
        experiment: str,
        event_type: str,  # "click" | "watch" | "rate"
        item_id: Optional[str] = None,
    ) -> None:
        """Track a conversion event for A/B analysis."""
        exp = self._experiments.get(experiment)
        if exp is None:
            return

        variant = exp.assign_variant(user_id)

        try:
            self.redis.hincrby(f"ab:{experiment}:{variant}", event_type, 1)
        except redis.RedisError:
            logger.warning("Failed to track A/B event to Redis")

    def get_experiment_stats(self, experiment: str) -> dict[str, Any]:
        """
        Retrieve current metrics for all variants in an experiment.

        Returns:
            {variant: {impressions, clicks, watches, ctr, engagement_rate}}
        """
        exp = self._experiments.get(experiment)
        if exp is None:
            return {}

        stats = {}
        try:
            for variant in exp.variants:
                raw = self.redis.hgetall(f"ab:{experiment}:{variant}")
                impressions = int(raw.get("impressions", 0))
                clicks = int(raw.get("click", 0))
                watches = int(raw.get("watch", 0))

                stats[variant] = {
                    "impressions": impressions,
                    "clicks": clicks,
                    "watches": watches,
                    "ctr": round(clicks / max(1, impressions), 4),
                    "engagement_rate": round(watches / max(1, impressions), 4),
                }
        except redis.RedisError as e:
            logger.error("Failed to fetch A/B stats: %s", e)

        return stats

    def compute_significance(
        self,
        experiment: str,
        metric: str = "ctr",
        baseline_variant: str = "control",
    ) -> dict[str, Any]:
        """
        Compute statistical significance between baseline and treatment variants
        using a two-proportion z-test.

        Returns lift, p-value, and significance flag.
        """
        from scipy import stats as scipy_stats

        exp_stats = self.get_experiment_stats(experiment)
        if baseline_variant not in exp_stats or len(exp_stats) < 2:
            return {}

        baseline = exp_stats[baseline_variant]
        baseline_n = baseline["impressions"]
        baseline_x = baseline["clicks"] if metric == "ctr" else baseline["watches"]

        results = {}
        for variant, vs in exp_stats.items():
            if variant == baseline_variant:
                continue
            n = vs["impressions"]
            x = vs["clicks"] if metric == "ctr" else vs["watches"]

            if baseline_n == 0 or n == 0:
                continue

            p1 = baseline_x / baseline_n
            p2 = x / n
            p_pool = (baseline_x + x) / (baseline_n + n)

            if p_pool == 0 or p_pool == 1:
                continue

            se = ((p_pool * (1 - p_pool)) * (1 / baseline_n + 1 / n)) ** 0.5
            if se == 0:
                continue

            z = (p2 - p1) / se
            p_value = 2 * (1 - scipy_stats.norm.cdf(abs(z)))
            lift = (p2 - p1) / max(p1, 1e-9)

            results[variant] = {
                "control_ctr": round(p1, 4),
                "variant_ctr": round(p2, 4),
                "lift": round(lift, 4),
                "p_value": round(p_value, 4),
                "significant": p_value < 0.05,
                "z_score": round(z, 4),
            }

        return results

    def list_experiments(self) -> list[str]:
        return list(self._experiments.keys())

    def pause_experiment(self, name: str) -> None:
        if name in self._experiments:
            self._experiments[name].status = "paused"

    def conclude_experiment(self, name: str) -> None:
        if name in self._experiments:
            self._experiments[name].status = "concluded"
