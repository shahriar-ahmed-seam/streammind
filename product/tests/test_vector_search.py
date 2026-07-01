"""Tests for FAISS vector search index."""

import pytest
import numpy as np
import tempfile
import os


@pytest.fixture
def small_embeddings():
    """128 random L2-normed 64-dim embeddings."""
    rng = np.random.default_rng(42)
    embs = rng.standard_normal((128, 64)).astype("float32")
    norms = np.linalg.norm(embs, axis=1, keepdims=True)
    return embs / norms


@pytest.fixture
def entity_ids():
    return list(range(128))


class TestFAISSIndexFlat:
    def test_build_and_search(self, small_embeddings, entity_ids):
        from src.vector_search.faiss_index import FAISSIndex

        idx = FAISSIndex(embedding_dim=64, index_type="flat")
        idx.build(small_embeddings, entity_ids)
        query = small_embeddings[:1]
        results = idx.search(query, top_k=10)
        assert len(results) == 10
        # Top result should be the query itself
        assert results[0][0] == 0

    def test_search_scores_descending(self, small_embeddings, entity_ids):
        from src.vector_search.faiss_index import FAISSIndex

        idx = FAISSIndex(embedding_dim=64, index_type="flat")
        idx.build(small_embeddings, entity_ids)
        results = idx.search(small_embeddings[:1], top_k=5)
        scores = [r[1] for r in results]
        assert scores == sorted(scores, reverse=True)

    def test_result_item_ids_are_from_corpus(self, small_embeddings, entity_ids):
        from src.vector_search.faiss_index import FAISSIndex

        idx = FAISSIndex(embedding_dim=64, index_type="flat")
        idx.build(small_embeddings, entity_ids)
        results = idx.search(small_embeddings[:1], top_k=10)
        for eid, _ in results:
            assert eid in entity_ids


class TestFAISSIndexHNSW:
    def test_build_and_search(self, small_embeddings, entity_ids):
        from src.vector_search.faiss_index import FAISSIndex

        idx = FAISSIndex(embedding_dim=64, index_type="hnsw")
        idx.build(small_embeddings, entity_ids)
        results = idx.search(small_embeddings[5:6], top_k=5)
        assert len(results) == 5

    def test_hnsw_top1_is_self(self, small_embeddings, entity_ids):
        from src.vector_search.faiss_index import FAISSIndex

        idx = FAISSIndex(embedding_dim=64, index_type="hnsw")
        idx.build(small_embeddings, entity_ids)
        for i in range(10):
            results = idx.search(small_embeddings[i : i + 1], top_k=1)
            assert results[0][0] == i


class TestFAISSSaveLoad:
    def test_save_and_reload(self, small_embeddings, entity_ids):
        from src.vector_search.faiss_index import FAISSIndex

        with tempfile.TemporaryDirectory() as tmpdir:
            idx = FAISSIndex(embedding_dim=64, index_type="flat")
            idx.build(small_embeddings, entity_ids)
            idx.save(tmpdir)

            idx2 = FAISSIndex(embedding_dim=64, index_type="flat")
            idx2.load(tmpdir)

            results_orig   = idx.search(small_embeddings[:1], top_k=5)
            results_loaded = idx2.search(small_embeddings[:1], top_k=5)
            assert [r[0] for r in results_orig] == [r[0] for r in results_loaded]


class TestBatchSearch:
    def test_batch_search_returns_list_of_lists(self, small_embeddings, entity_ids):
        from src.vector_search.faiss_index import FAISSIndex

        idx = FAISSIndex(embedding_dim=64, index_type="flat")
        idx.build(small_embeddings, entity_ids)
        queries  = small_embeddings[:4]
        results  = idx.batch_search(queries, top_k=5)
        assert len(results) == 4
        for r in results:
            assert len(r) == 5


class TestIndexStats:
    def test_get_stats(self, small_embeddings, entity_ids):
        from src.vector_search.faiss_index import FAISSIndex

        idx = FAISSIndex(embedding_dim=64, index_type="flat")
        idx.build(small_embeddings, entity_ids)
        stats = idx.get_stats()
        assert stats["total_vectors"] == 128
        assert stats["embedding_dim"] == 64
        assert "index_type" in stats
