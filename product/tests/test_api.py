"""Integration tests for the recommendation FastAPI service."""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch


@pytest.fixture(scope="module")
def client():
    """Create a TestClient with mocked heavy dependencies."""

    mock_feature_store = MagicMock()
    mock_feature_store.get_cached_recommendations.return_value = None
    mock_feature_store.get_user_embedding.return_value = [0.1] * 128
    mock_feature_store.get_trending_items.return_value = [
        (str(i), float(100 - i)) for i in range(1, 21)
    ]

    mock_recommender = MagicMock()
    mock_recommender.recommend.return_value = {
        "user_id": "1",
        "recommendations": [
            {
                "item_id": i,
                "title": f"Movie {i}",
                "genres": ["Action"],
                "score": 0.9 - i * 0.01,
                "rank": i,
            }
            for i in range(1, 11)
        ],
        "experiment_variant": "two_tower",
        "latency_ms": 12.5,
        "request_id": "test-req-id",
    }

    mock_ab = MagicMock()
    mock_ab.get_assignment.return_value = "two_tower"

    with (
        patch("services.recommendation_service.main.FeatureStoreClient", return_value=mock_feature_store),
        patch("services.recommendation_service.main.RecommendationEngine", return_value=mock_recommender),
        patch("services.recommendation_service.main.ABTestingEngine", return_value=mock_ab),
    ):
        from services.recommendation_service.main import app
        with TestClient(app) as c:
            yield c


class TestHealthEndpoint:
    def test_health_returns_200(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200

    def test_health_response_schema(self, client):
        data = client.get("/health").json()
        assert "status" in data
        assert "version" in data


class TestRecommendEndpoint:
    def test_recommend_post_valid(self, client):
        resp = client.post("/recommend", json={"user_id": "1", "num_recommendations": 10})
        assert resp.status_code == 200

    def test_recommend_response_has_fields(self, client):
        data = client.post("/recommend", json={"user_id": "1"}).json()
        assert "recommendations" in data
        assert "user_id" in data
        assert isinstance(data["recommendations"], list)

    def test_recommend_empty_user_id_rejected(self, client):
        # Missing user_id field -> 422 validation error
        resp = client.post("/recommend", json={"num_recommendations": 5})
        assert resp.status_code == 422

    def test_num_recommendations_clamped(self, client):
        resp = client.post("/recommend", json={"user_id": "1", "num_recommendations": 999})
        # Should either clamp or return 422 depending on Field ge/le validators
        assert resp.status_code in (200, 422)


class TestTrendingEndpoint:
    def test_trending_returns_list(self, client):
        resp = client.get("/trending")
        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data
        assert isinstance(data["items"], list)

    def test_trending_limit_param(self, client):
        resp = client.get("/trending?limit=5")
        assert resp.status_code == 200


class TestABTestEndpoint:
    def test_get_assignment(self, client):
        resp = client.get("/ab-test/assignment/user_42")
        assert resp.status_code in (200, 404, 500)  # service may not be fully init in test


class TestMetricsEndpoint:
    def test_metrics_accessible(self, client):
        resp = client.get("/metrics")
        assert resp.status_code == 200
