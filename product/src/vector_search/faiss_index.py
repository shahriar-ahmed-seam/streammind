"""
FAISS vector index management for Approximate Nearest Neighbor (ANN) search.

Supports:
  - IndexFlatIP  : exact inner product search (for evaluation/small datasets)
  - IndexIVFFlat : inverted file index (fast, moderate recall)
  - IndexHNSW    : hierarchical navigable small world (best recall/speed tradeoff)

Used in Stage 1 (Candidate Generation):
  1. At training time: build index from all item embeddings
  2. At inference:     given user embedding → find Top-K nearest items
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Optional

import faiss
import numpy as np

logger = logging.getLogger(__name__)

EMBEDDING_DIR = Path("data/embeddings")
INDEX_DIR = Path("data/faiss")


class FAISSIndex:
    """
    Manages a FAISS vector index for movie item embeddings.

    Index types:
      "Flat"   – exact search, slowest, highest recall (good for < 100K items)
      "IVF"    – partitioned coarse quantizer, ~10x faster, slight recall drop
      "HNSW"   – graph-based, excellent speed/recall, no GPU needed

    For MovieLens-scale (3884 movies), Flat is fast enough.
    For Netflix-scale (millions), use HNSW or GPU-enabled IVF.
    """

    def __init__(
        self,
        embedding_dim: int = 128,
        index_type: str = "HNSW",
        nlist: int = 100,       # IVF: number of Voronoi cells
        nprobe: int = 10,       # IVF: cells to search at query time
        hnsw_m: int = 32,       # HNSW: number of connections per node
        use_gpu: bool = False,
    ) -> None:
        self.embedding_dim = embedding_dim
        self.index_type = index_type
        self.nlist = nlist
        self.nprobe = nprobe
        self.hnsw_m = hnsw_m
        self.use_gpu = use_gpu

        self.index: Optional[faiss.Index] = None
        self.id_to_entity: dict[int, str] = {}  # FAISS index pos → real item ID
        self.entity_to_id: dict[str, int] = {}  # real item ID → FAISS index pos

    def _build_flat_index(self) -> faiss.Index:
        """Exact inner product search (use after L2-normalizing vectors)."""
        return faiss.IndexFlatIP(self.embedding_dim)

    def _build_ivf_index(self, embeddings: np.ndarray) -> faiss.Index:
        """IVF with flat (no quantization within cells)."""
        quantizer = faiss.IndexFlatIP(self.embedding_dim)
        index = faiss.IndexIVFFlat(quantizer, self.embedding_dim, self.nlist, faiss.METRIC_INNER_PRODUCT)
        index.train(embeddings)
        index.nprobe = self.nprobe
        return index

    def _build_hnsw_index(self) -> faiss.Index:
        """HNSW: best latency/recall trade-off, no training needed."""
        index = faiss.IndexHNSWFlat(self.embedding_dim, self.hnsw_m, faiss.METRIC_INNER_PRODUCT)
        index.hnsw.efConstruction = 200   # higher → better recall, slower build
        index.hnsw.efSearch = 64           # higher → better recall at query time
        return index

    def build(
        self,
        embeddings: np.ndarray,
        entity_ids: list[str],
    ) -> None:
        """
        Build FAISS index from embedding matrix.

        Args:
            embeddings:  (N, D) float32 L2-normalized embeddings
            entity_ids:  list of N real item IDs (str)
        """
        assert embeddings.shape[0] == len(entity_ids), "Embedding count must match entity_ids"
        assert embeddings.shape[1] == self.embedding_dim, f"Expected dim {self.embedding_dim}"
        assert embeddings.dtype == np.float32, "Embeddings must be float32"

        # Ensure unit vectors for cosine similarity via inner product
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        embeddings = embeddings / (norms + 1e-8)

        logger.info("Building FAISS %s index: %d vectors, dim=%d",
                    self.index_type, len(embeddings), self.embedding_dim)

        t0 = time.time()
        if self.index_type == "Flat":
            self.index = self._build_flat_index()
        elif self.index_type == "IVF":
            self.index = self._build_ivf_index(embeddings)
        elif self.index_type == "HNSW":
            self.index = self._build_hnsw_index()
        else:
            raise ValueError(f"Unknown index type: {self.index_type}")

        if self.use_gpu:
            res = faiss.StandardGpuResources()
            self.index = faiss.index_cpu_to_gpu(res, 0, self.index)

        self.index.add(embeddings)
        build_time = time.time() - t0

        # Build bidirectional ID mapping
        self.id_to_entity = {i: eid for i, eid in enumerate(entity_ids)}
        self.entity_to_id = {eid: i for i, eid in enumerate(entity_ids)}

        logger.info(
            "Index built: %d vectors in %.2fs | index_size=%d",
            self.index.ntotal, build_time, self.index.ntotal
        )

    def search(
        self,
        query_embedding: np.ndarray,
        top_k: int = 500,
    ) -> list[tuple[str, float]]:
        """
        Search for Top-K nearest items to a query embedding.

        Args:
            query_embedding: (D,) or (1, D) float32 vector
            top_k:          number of candidates to return

        Returns:
            list of (entity_id, similarity_score) sorted by score desc
        """
        if self.index is None:
            raise RuntimeError("Index not built. Call build() or load() first.")

        q = query_embedding.astype(np.float32)
        if q.ndim == 1:
            q = q.reshape(1, -1)

        # Normalize query
        q = q / (np.linalg.norm(q, axis=1, keepdims=True) + 1e-8)

        scores, indices = self.index.search(q, top_k)

        results = []
        for idx, score in zip(indices[0], scores[0]):
            if idx == -1:  # FAISS returns -1 for unfound
                continue
            entity_id = self.id_to_entity.get(int(idx))
            if entity_id is not None:
                results.append((entity_id, float(score)))

        return results

    def batch_search(
        self,
        query_embeddings: np.ndarray,
        top_k: int = 500,
    ) -> list[list[tuple[str, float]]]:
        """
        Batch search for multiple query embeddings.

        Args:
            query_embeddings: (B, D) float32 matrix
            top_k: candidates per query

        Returns:
            List of B result lists, each containing (entity_id, score) tuples
        """
        if self.index is None:
            raise RuntimeError("Index not built.")

        q = query_embeddings.astype(np.float32)
        q = q / (np.linalg.norm(q, axis=1, keepdims=True) + 1e-8)

        scores_batch, indices_batch = self.index.search(q, top_k)

        results = []
        for scores, indices in zip(scores_batch, indices_batch):
            row = []
            for idx, score in zip(indices, scores):
                if idx == -1:
                    continue
                entity_id = self.id_to_entity.get(int(idx))
                if entity_id:
                    row.append((entity_id, float(score)))
            results.append(row)
        return results

    def save(self, output_dir: Path = INDEX_DIR) -> None:
        """Save FAISS index and ID mappings to disk."""
        output_dir.mkdir(parents=True, exist_ok=True)
        index_path = output_dir / f"index_{self.index_type.lower()}.faiss"
        map_path = output_dir / "id_mapping.npy"

        # If using GPU, move back to CPU before saving
        cpu_index = faiss.index_gpu_to_cpu(self.index) if self.use_gpu else self.index
        faiss.write_index(cpu_index, str(index_path))

        np.save(map_path, {
            "id_to_entity": self.id_to_entity,
            "entity_to_id": self.entity_to_id,
            "embedding_dim": self.embedding_dim,
            "index_type": self.index_type,
        })

        logger.info("FAISS index saved to %s", index_path)

    def load(self, index_dir: Path = INDEX_DIR) -> None:
        """Load FAISS index and ID mappings from disk."""
        index_path = index_dir / f"index_{self.index_type.lower()}.faiss"
        map_path = index_dir / "id_mapping.npy"

        if not index_path.exists():
            raise FileNotFoundError(f"FAISS index not found: {index_path}")

        self.index = faiss.read_index(str(index_path))
        if self.use_gpu:
            res = faiss.StandardGpuResources()
            self.index = faiss.index_cpu_to_gpu(res, 0, self.index)

        mapping = np.load(map_path, allow_pickle=True).item()
        self.id_to_entity = mapping["id_to_entity"]
        self.entity_to_id = mapping["entity_to_id"]
        self.embedding_dim = mapping["embedding_dim"]

        logger.info(
            "FAISS index loaded: %d vectors, dim=%d, type=%s",
            self.index.ntotal, self.embedding_dim, self.index_type
        )

    def get_stats(self) -> dict:
        if self.index is None:
            return {"status": "not_built"}
        return {
            "status": "ready",
            "num_vectors": self.index.ntotal,
            "embedding_dim": self.embedding_dim,
            "index_type": self.index_type,
            "num_entities": len(self.id_to_entity),
        }


def build_index_from_embeddings(
    embedding_dir: Path = EMBEDDING_DIR,
    index_dir: Path = INDEX_DIR,
    prefix: str = "item",
    index_type: str = "HNSW",
    embedding_dim: int = 128,
) -> FAISSIndex:
    """
    Convenience function to build and save a FAISS index
    from pre-computed embeddings on disk.
    """
    from src.models.embeddings import load_embeddings
    import pandas as pd

    embeddings, id_map = load_embeddings(embedding_dir, prefix=prefix)
    entity_ids = id_map.sort_values("index")["entity_id"].tolist()

    index = FAISSIndex(embedding_dim=embedding_dim, index_type=index_type)
    index.build(embeddings, entity_ids)
    index.save(index_dir)

    return index


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--build", action="store_true", help="Build FAISS index from embeddings")
    parser.add_argument("--index-type", default="HNSW", choices=["Flat", "IVF", "HNSW"])
    parser.add_argument("--embedding-dim", type=int, default=128)
    args = parser.parse_args()

    if args.build:
        logger.info("Building FAISS index (type=%s)…", args.index_type)
        idx = build_index_from_embeddings(
            index_type=args.index_type,
            embedding_dim=args.embedding_dim,
        )
        logger.info("Index stats: %s", idx.get_stats())
