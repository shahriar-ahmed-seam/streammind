"""
FastAPI Recommendation Service – main application entry point.

Provides:
  POST /recommend              – real-time recommendation generation
  GET  /user/{user_id}/recommendations  – cached personalized recommendations
  GET  /trending               – global trending movies
  GET  /health                 – service health check
  GET  /metrics                – Prometheus metrics
  GET  /ab-test/{user_id}     – A/B test variant assignment
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from typing import Any

import structlog
import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from prometheus_client import (
    Counter,
    Histogram,
    Gauge,
    generate_latest,
    CONTENT_TYPE_LATEST,
)

from services.recommendation_service.recommender import RecommendationEngine
from services.recommendation_service.schemas import (
    RecommendRequest,
    RecommendResponse,
    TrendingResponse,
    HealthResponse,
    EventRequest,
    MovieRecommendation,
)
from src.features.feature_store import FeatureStoreClient
from src.experimentation.ab_testing import ABTestingEngine

# ── Structured logging ────────────────────────────────────────────────────────
structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.add_log_level,
        structlog.processors.JSONRenderer(),
    ]
)
log = structlog.get_logger()

# ── Prometheus Metrics ─────────────────────────────────────────────────────────
RECOMMENDATION_LATENCY = Histogram(
    "recommendation_latency_seconds",
    "End-to-end recommendation latency",
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5],
)
RECOMMENDATIONS_SERVED = Counter(
    "recommendations_served_total",
    "Total number of recommendation requests served",
    ["model_variant", "cache_hit"],
)
CANDIDATE_GEN_LATENCY = Histogram(
    "candidate_generation_latency_seconds",
    "Stage 1 candidate generation latency",
)
RANKING_LATENCY = Histogram(
    "ranking_latency_seconds",
    "Stage 2 ranking latency",
)
CTR_GAUGE = Gauge(
    "ctr_rate",
    "Current estimated click-through rate"
)
ACTIVE_REQUESTS = Gauge(
    "active_requests",
    "Number of requests currently being processed",
)

# ── Global instances ──────────────────────────────────────────────────────────
engine: RecommendationEngine
feature_store: FeatureStoreClient
ab_engine: ABTestingEngine


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize heavy resources on startup, clean up on shutdown."""
    global engine, feature_store, ab_engine

    log.info("starting_recommendation_service")

    feature_store = FeatureStoreClient()
    if not feature_store.ping():
        log.warning("redis_not_reachable_using_degraded_mode")

    ab_engine = ABTestingEngine()
    ab_engine.register_experiment(
        name="ranking_model",
        variants=["matrix_factorization", "two_tower", "hybrid"],
        traffic_split=[0.33, 0.34, 0.33],
    )

    engine = RecommendationEngine(
        feature_store=feature_store,
        ab_engine=ab_engine,
    )
    await engine.initialize()

    log.info("service_ready")
    yield

    log.info("shutting_down_service")
    engine.cleanup()


# ── FastAPI App ───────────────────────────────────────────────────────────────
app = FastAPI(
    title="StreamMind Ultra – Recommendation API",
    description="Production-grade real-time recommendation service",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=1000)


# ── Middleware: request timing ─────────────────────────────────────────────────
@app.middleware("http")
async def track_metrics(request: Request, call_next):
    ACTIVE_REQUESTS.inc()
    start = time.perf_counter()
    try:
        response = await call_next(request)
        return response
    finally:
        ACTIVE_REQUESTS.dec()
        duration = time.perf_counter() - start
        log.debug(
            "request_completed",
            path=request.url.path,
            method=request.method,
            duration_ms=round(duration * 1000, 2),
        )


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check():
    """Service health check."""
    redis_ok = feature_store.ping()
    index_stats = engine.faiss_index.get_stats() if engine.faiss_index else {}
    return HealthResponse(
        status="healthy" if redis_ok else "degraded",
        redis_connected=redis_ok,
        faiss_ready=index_stats.get("status") == "ready",
        models_loaded=engine.models_loaded,
        index_size=index_stats.get("num_vectors", 0),
    )


@app.get("/metrics", tags=["System"])
async def metrics():
    """Prometheus metrics endpoint."""
    return PlainTextResponse(
        generate_latest().decode("utf-8"),
        media_type=CONTENT_TYPE_LATEST,
    )


@app.post("/recommend", response_model=RecommendResponse, tags=["Recommendations"])
async def recommend(request: RecommendRequest):
    """
    Generate personalized recommendations for a user.

    The recommendation pipeline:
    1. Check Redis cache → return immediately if hit
    2. Fetch user features from online feature store
    3. [Stage 1] Generate candidate items via FAISS ANN search
    4. [Stage 2] Rank candidates using LightGBM/DNN ranker
    5. Apply business rules (dedup, filter)
    6. Cache result in Redis
    7. Return ranked list
    """
    with RECOMMENDATION_LATENCY.time():
        ACTIVE_REQUESTS.inc()
        try:
            t0 = time.perf_counter()

            # A/B test: select model variant for this user
            variant = ab_engine.get_variant(request.user_id, "ranking_model")

            recommendations, cache_hit, stage_times = await engine.recommend(
                user_id=request.user_id,
                limit=request.limit,
                context=request.context,
                model_variant=variant,
                exclude_watched=request.exclude_watched,
            )

            latency_ms = round((time.perf_counter() - t0) * 1000, 2)

            # Track sub-stage latencies
            if stage_times.get("candidate_gen"):
                CANDIDATE_GEN_LATENCY.observe(stage_times["candidate_gen"])
            if stage_times.get("ranking"):
                RANKING_LATENCY.observe(stage_times["ranking"])

            RECOMMENDATIONS_SERVED.labels(
                model_variant=variant,
                cache_hit=str(cache_hit),
            ).inc()

            log.info(
                "recommendation_served",
                user_id=request.user_id,
                num_results=len(recommendations),
                variant=variant,
                cache_hit=cache_hit,
                latency_ms=latency_ms,
            )

            return RecommendResponse(
                user_id=request.user_id,
                recommendations=recommendations,
                model_variant=variant,
                latency_ms=latency_ms,
                cache_hit=cache_hit,
            )

        except Exception as e:
            log.error("recommendation_failed", user_id=request.user_id, error=str(e))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Recommendation generation failed: {str(e)}",
            )
        finally:
            ACTIVE_REQUESTS.dec()


@app.get(
    "/user/{user_id}/recommendations",
    response_model=RecommendResponse,
    tags=["Recommendations"],
)
async def get_user_recommendations(user_id: str, limit: int = 20):
    """
    Get personalized recommendations for a user (GET endpoint).
    Suitable for frontend polling with caching.
    """
    request = RecommendRequest(user_id=user_id, limit=limit)
    return await recommend(request)


@app.get("/trending", response_model=TrendingResponse, tags=["Recommendations"])
async def get_trending(limit: int = 50):
    """
    Get globally trending movies based on recent interaction signals.
    Updated in real-time by the Kafka consumer.
    """
    item_ids = feature_store.get_trending_items(limit=limit)
    movies = await engine.enrich_movie_metadata(item_ids)
    return TrendingResponse(movies=movies, count=len(movies))


@app.get("/ab-test/assignment/{user_id}", tags=["Experimentation"])
async def get_ab_assignment(user_id: str):
    """Get the current A/B test variant assignment for a user."""
    assignments = {
        exp: ab_engine.get_variant(user_id, exp)
        for exp in ab_engine.list_experiments()
    }
    return {"user_id": user_id, "assignments": assignments}


@app.post("/ab-test/track", tags=["Experimentation"])
async def track_ab_event(
    user_id: str,
    experiment: str,
    event_type: str,
    item_id: str = None,
):
    """Track A/B test conversion events (clicks, watches)."""
    ab_engine.track_event(
        user_id=user_id,
        experiment=experiment,
        event_type=event_type,
        item_id=item_id,
    )
    return {"status": "tracked"}


@app.get("/user/{user_id}/history", tags=["User"])
async def get_user_history(user_id: str, limit: int = 20):
    """Get recently watched items for a user."""
    features = feature_store.get_user_features(user_id)
    return {
        "user_id": user_id,
        "watch_count_7d": features.get("user_watch_count_7d", 0),
        "avg_rating": round(float(features.get("user_avg_rating_30d", 3.5)), 2),
        "last_active": features.get("user_last_active_ts"),
    }


if __name__ == "__main__":
    uvicorn.run(
        "services.recommendation_service.main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
        workers=1,
        log_level="info",
    )
