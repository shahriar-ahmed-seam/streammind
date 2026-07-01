"""Unit tests for ML models."""

import pytest
import torch
import numpy as np


# ── Two-Tower ─────────────────────────────────────────────────────────────────

class TestTwoTowerModel:
    def setup_method(self):
        from src.models.two_tower import TwoTowerModel

        self.model = TwoTowerModel(
            user_feature_dim=16,
            item_feature_dim=16,
            embedding_dim=64,
            hidden_dims=[128, 64],
        )

    def test_forward_returns_correct_shape(self):
        B = 8
        user_feats = torch.randn(B, 16)
        item_feats = torch.randn(B, 16)
        user_emb, item_emb = self.model(user_feats, item_feats)
        assert user_emb.shape == (B, 64)
        assert item_emb.shape == (B, 64)

    def test_embeddings_are_l2_normalised(self):
        user_feats = torch.randn(4, 16)
        item_feats = torch.randn(4, 16)
        user_emb, item_emb = self.model(user_feats, item_feats)
        norms = user_emb.norm(dim=-1)
        assert torch.allclose(norms, torch.ones(4), atol=1e-5)

    def test_infonce_loss_positive(self):
        from src.models.two_tower import TwoTowerModel

        model = TwoTowerModel(user_feature_dim=8, item_feature_dim=8, embedding_dim=32)
        user_feats = torch.randn(16, 8)
        item_feats = torch.randn(16, 8)
        user_emb, item_emb = model(user_feats, item_feats)
        loss = model.compute_loss(user_emb, item_emb)
        assert loss.item() > 0

    def test_get_user_embedding_shape(self):
        feats = torch.randn(1, 16)
        emb = self.model.get_user_embedding(feats)
        assert emb.shape == (1, 64)

    def test_get_item_embeddings_batch(self):
        B = 32
        feats = torch.randn(B, 16)
        embs = self.model.get_item_embeddings(feats)
        assert embs.shape == (B, 64)


# ── Matrix Factorization ──────────────────────────────────────────────────────

class TestMatrixFactorization:
    def setup_method(self):
        from src.models.matrix_factorization import MatrixFactorization

        self.model = MatrixFactorization(num_users=100, num_items=200, embedding_dim=32)

    def test_forward_returns_scores(self):
        users = torch.randint(0, 100, (16,))
        items = torch.randint(0, 200, (16,))
        scores = self.model(users, items)
        assert scores.shape == (16,)
        assert not torch.isnan(scores).any()

    def test_bpr_loss_positive(self):
        users = torch.randint(0, 100, (8,))
        pos  = torch.randint(0, 200, (8,))
        neg  = torch.randint(0, 200, (8,))
        loss = self.model.bpr_loss(users, pos, neg)
        assert loss.item() > 0

    def test_predict_all_items(self):
        user_idx = torch.tensor([0, 1, 2])
        scores = self.model.predict_all_items(user_idx)
        assert scores.shape == (3, 200)


class TestNeuralMF:
    def test_forward_shape(self):
        from src.models.matrix_factorization import NeuralMatrixFactorization

        model = NeuralMatrixFactorization(num_users=50, num_items=100, mf_dim=16, mlp_dims=[32, 16])
        users = torch.randint(0, 50, (8,))
        items = torch.randint(0, 100, (8,))
        scores = model(users, items)
        assert scores.shape == (8,)
        # Scores should be in [0, 1] (sigmoid output)
        assert (scores >= 0).all() and (scores <= 1).all()


# ── Ranking Model ─────────────────────────────────────────────────────────────

class TestDeepNeuralRanker:
    def setup_method(self):
        from src.models.ranking_model import DeepNeuralRanker, RANKING_FEATURES

        self.num_features = len(RANKING_FEATURES)
        self.model = DeepNeuralRanker(input_dim=self.num_features, hidden_dims=[64, 32])

    def test_forward_shape(self):
        X = torch.randn(16, self.num_features)
        scores = self.model(X)
        assert scores.shape == (16,)

    def test_scores_finite(self):
        X = torch.randn(8, self.num_features)
        scores = self.model(X)
        assert torch.isfinite(scores).all()


class TestFeatureCrossLayer:
    def test_output_dim(self):
        from src.models.ranking_model import FeatureCrossLayer

        layer = FeatureCrossLayer(input_dim=10)
        x = torch.randn(4, 10)
        out = layer(x)
        # Should have original dim + cross term pairs
        assert out.shape[0] == 4
        assert out.shape[1] > 10

    def test_no_nan_output(self):
        from src.models.ranking_model import FeatureCrossLayer

        layer = FeatureCrossLayer(input_dim=8)
        x = torch.randn(16, 8)
        out = layer(x)
        assert not torch.isnan(out).any()


# ── Embedding utilities ───────────────────────────────────────────────────────

class TestEmbeddingIO:
    def test_save_and_load_roundtrip(self, tmp_path):
        from src.models.embeddings import save_embeddings, load_embeddings

        embs = np.random.randn(50, 64).astype("float32")
        ids  = list(range(50))
        npy_path = tmp_path / "embs.npy"
        map_path = tmp_path / "ids.parquet"

        save_embeddings(embs, ids, npy_path, map_path)
        loaded_embs, loaded_ids = load_embeddings(npy_path, map_path)

        assert np.allclose(embs, loaded_embs, atol=1e-6)
        assert loaded_ids == ids
