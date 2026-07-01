"""Tests for the Redis-backed FeatureStoreClient."""

import pytest
import json
from unittest.mock import MagicMock, patch, call


@pytest.fixture
def mock_redis():
    """Return a MagicMock that simulates a Redis client."""
    r = MagicMock()
    # Simulate hgetall returning bytes
    r.hgetall.return_value = {
        b"age": b"35",
        b"gender": b"M",
        b"total_interactions": b"120",
    }
    r.hget.return_value = None
    r.get.return_value = None
    r.zrevrange.return_value = [(b"42", 0.95), (b"101", 0.87), (b"7", 0.72)]
    return r


@pytest.fixture
def feature_store(mock_redis):
    with patch("src.features.feature_store.redis.Redis", return_value=mock_redis):
        from src.features.feature_store import FeatureStoreClient
        client = FeatureStoreClient(host="localhost", port=6379)
        client.redis = mock_redis
        return client


class TestUserFeatures:
    def test_get_user_features_returns_dict(self, feature_store, mock_redis):
        result = feature_store.get_user_features("user_1")
        assert isinstance(result, dict)
        mock_redis.hgetall.assert_called()

    def test_set_user_features_calls_hmset(self, feature_store, mock_redis):
        feature_store.set_user_features("user_1", {"age": 25, "gender": "F"})
        mock_redis.hset.assert_called()

    def test_increment_user_counter(self, feature_store, mock_redis):
        feature_store.increment_user_counter("user_1", "watch_count")
        mock_redis.hincrby.assert_called_once()

    def test_update_user_embedding(self, feature_store, mock_redis):
        embedding = [0.1] * 128
        feature_store.update_user_embedding("user_1", embedding)
        mock_redis.set.assert_called()


class TestItemFeatures:
    def test_get_item_features(self, feature_store, mock_redis):
        result = feature_store.get_item_features("item_42")
        assert isinstance(result, dict)

    def test_bulk_set_item_features(self, feature_store, mock_redis):
        items = {
            "1": {"title": "Movie A", "avg_rating": 4.2},
            "2": {"title": "Movie B", "avg_rating": 3.8},
        }
        feature_store.bulk_set_item_features(items)
        # Pipeline should be used for bulk writes
        assert mock_redis.pipeline.called or mock_redis.hset.called


class TestTrending:
    def test_get_trending_items_returns_list(self, feature_store, mock_redis):
        items = feature_store.get_trending_items(top_k=3)
        assert isinstance(items, list)
        assert len(items) == 3

    def test_trending_item_format(self, feature_store, mock_redis):
        items = feature_store.get_trending_items(top_k=3)
        for item_id, score in items:
            assert isinstance(item_id, str)
            assert isinstance(score, float)

    def test_update_trending_score(self, feature_store, mock_redis):
        feature_store.update_trending_score("item_42", 0.99)
        mock_redis.zadd.assert_called()


class TestRecommendationCache:
    def test_cache_miss_returns_none(self, feature_store, mock_redis):
        mock_redis.get.return_value = None
        result = feature_store.get_cached_recommendations("user_999")
        assert result is None

    def test_cache_hit_returns_list(self, feature_store, mock_redis):
        cached = json.dumps([{"item_id": 1, "score": 0.9}])
        mock_redis.get.return_value = cached.encode()
        result = feature_store.get_cached_recommendations("user_1")
        assert result is not None
        assert isinstance(result, list)
        assert result[0]["item_id"] == 1

    def test_cache_recommendations(self, feature_store, mock_redis):
        recs = [{"item_id": 1, "score": 0.9}, {"item_id": 2, "score": 0.8}]
        feature_store.cache_recommendations("user_1", recs)
        mock_redis.setex.assert_called()

    def test_invalidate_recommendations(self, feature_store, mock_redis):
        feature_store.invalidate_recommendations("user_1")
        mock_redis.delete.assert_called()
