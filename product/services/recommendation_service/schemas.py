"""
Pydantic schemas for the Recommendation Service API.
"""

from __future__ import annotations

from typing import Any, Optional
from pydantic import BaseModel, Field


class MovieRecommendation(BaseModel):
    movie_id: str
    title: str = ""
    genres: list[str] = Field(default_factory=list)
    year: Optional[int] = None
    score: float = Field(ge=0.0, le=1.0, description="Ranking score (higher = better)")
    popularity_score: float = 0.0
    avg_rating: float = 3.5
    reason: str = ""              # 'because you watched X', 'trending', etc.


class RecommendRequest(BaseModel):
    user_id: str = Field(..., description="User identifier")
    limit: int = Field(default=20, ge=1, le=100)
    context: dict[str, Any] = Field(default_factory=dict)
    exclude_watched: bool = True


class RecommendResponse(BaseModel):
    user_id: str
    recommendations: list[MovieRecommendation]
    model_variant: str
    latency_ms: float
    cache_hit: bool


class TrendingResponse(BaseModel):
    movies: list[MovieRecommendation]
    count: int


class HealthResponse(BaseModel):
    status: str             # "healthy" | "degraded"
    redis_connected: bool
    faiss_ready: bool
    models_loaded: bool
    index_size: int


class EventRequest(BaseModel):
    user_id: str
    event_type: str         # watch_movie | click_movie | rate_movie | search_movie
    item_id: Optional[str] = None
    rating: Optional[float] = Field(default=None, ge=1.0, le=5.0)
    watch_duration_sec: Optional[int] = None
    query: Optional[str] = None
    session_id: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class EventResponse(BaseModel):
    status: str = "accepted"
    event_id: str
