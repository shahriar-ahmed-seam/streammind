# StreamMind Ultra — Complete Technical Documentation

> A production-grade, Netflix-style movie recommendation system demonstrating every pillar of modern MLOps: real-time streaming, two-stage retrieval-ranking, online feature stores, experiment tracking, A/B testing, and full observability.

---

## Table of Contents

1. [System Architecture Overview](#1-system-architecture-overview)
2. [Recommendation Theory: Two-Stage Pipeline](#2-recommendation-theory-two-stage-pipeline)
3. [Model 1 — Two-Tower Neural Network (Retrieval)](#3-model-1--two-tower-neural-network-retrieval)
4. [Model 2 — Matrix Factorization with BPR (Retrieval)](#4-model-2--matrix-factorization-with-bpr-retrieval)
5. [Model 3 — LightGBM LambdaRank (Ranking)](#5-model-3--lightgbm-lambdarank-ranking)
6. [Model 4 — Deep Neural Ranker (Ranking)](#6-model-4--deep-neural-ranker-ranking)
7. [Vector Search with FAISS](#7-vector-search-with-faiss)
8. [Feature Store (Online & Offline)](#8-feature-store-online--offline)
9. [Real-Time Streaming with Apache Kafka](#9-real-time-streaming-with-apache-kafka)
10. [A/B Testing & Experimentation](#10-ab-testing--experimentation)
11. [MLflow — Experiment Tracking](#11-mlflow--experiment-tracking)
12. [Apache Airflow — Pipeline Orchestration](#12-apache-airflow--pipeline-orchestration)
13. [Monitoring with Prometheus & Grafana](#13-monitoring-with-prometheus--grafana)
14. [REST API Service (FastAPI)](#14-rest-api-service-fastapi)
15. [Frontend (React + TypeScript)](#15-frontend-react--typescript)
16. [Containerisation & Infrastructure (Docker + Kubernetes)](#16-containerisation--infrastructure-docker--kubernetes)
17. [Data Flow: End-to-End Request Lifecycle](#17-data-flow-end-to-end-request-lifecycle)
18. [Evaluation Metrics](#18-evaluation-metrics)

---

## 1. System Architecture Overview

StreamMind Ultra is not a single model — it is an **ML system**: a collection of models, services, pipelines, and infrastructure that work together to serve personalised recommendations in real time.

```
┌─────────────────────────────────────────────────────────────────────┐
│                        USER BROWSER                                 │
│                  React SPA  (localhost:3000)                        │
└────────────────────────────┬────────────────────────────────────────┘
                             │ HTTP
┌────────────────────────────▼────────────────────────────────────────┐
│             Recommendation Service  (FastAPI  :8000)                │
│   POST /recommend  ──►  Two-Stage Pipeline  ──►  JSON response      │
│   GET  /trending   ──►  Redis sorted set    ──►  JSON response      │
└───────┬─────────────────────┬───────────────────────────────────────┘
        │                     │
        ▼                     ▼
 ┌─────────────┐      ┌──────────────┐
 │  Redis      │      │  FAISS Index │
 │  :6379      │      │  (disk vol)  │
 │  feature    │      │  HNSW 128-d  │
 │  store &    │      │  100+ items  │
 │  rec cache  │      └──────────────┘
 └──────┬──────┘
        │ feature updates
        ▼
┌───────────────────────┐    ┌────────────────────────────┐
│  Event Service :8001  │◄───│  User clicks / watches     │
│  (FastAPI)            │    │  (frontend events)         │
└──────────┬────────────┘    └────────────────────────────┘
           │ Kafka produce
           ▼
┌──────────────────────┐
│  Apache Kafka :9092  │  topic: user-events
└──────────┬───────────┘
           │ Kafka consume
           ▼
┌──────────────────────┐     Redis online store update
│  Kafka Consumer      │───► trending scores, user/item features
│  (streaming/)        │
└──────────────────────┘

Supporting Infrastructure:
  PostgreSQL  :5432   (metadata, Airflow, MLflow backend)
  MLflow      :5000   (experiment tracking & model registry)
  Prometheus  :9090   (metrics scraping)
  Grafana     :3001   (dashboards)
  Kafka UI    :8090   (topic browser)
  Airflow     :8080   (DAG orchestration — optional profile)
```

Every component runs as a Docker container orchestrated by `docker-compose.yml`. The project is also Kubernetes-ready (`mlops/kubernetes/`).

---

## 2. Recommendation Theory: Two-Stage Pipeline

### Why Two Stages?

A production catalogue can have millions of items. Ranking every item with a complex model for every user request would be impossibly slow. The industry-standard solution (used by Netflix, YouTube, Spotify) is a **two-stage funnel**:

```
Entire catalogue  (N = millions)
        │
        │  Stage 1: FAST Retrieval (ANN search)
        │  Goal: reduce N → ~500 "good enough" candidates
        ▼
Candidate pool   (K = 500)
        │
        │  Stage 2: SLOW Ranking (complex model)
        │  Goal: fine-rank the 500 with full feature context
        ▼
Final ranked list (L = 20)
        │
        ▼
User sees their personalised page
```

**Stage 1 — Retrieval (speed matters)**
- Uses embedding dot-product similarity
- FAISS HNSW index makes this sub-millisecond even at millions of items
- Models: Two-Tower neural net OR Matrix Factorisation

**Stage 2 — Ranking (accuracy matters)**
- Uses 12 rich features (user history, item quality, temporal context)
- Models: LightGBM LambdaRank OR Deep Neural Ranker
- Only runs on the ~500 candidates, so compute cost is manageable

### Implementation Entry Point

`services/recommendation_service/recommender.py` — `RecommendationEngine.recommend()`

---

## 3. Model 1 — Two-Tower Neural Network (Retrieval)

**File:** `src/models/two_tower.py`
**Training:** `src/training/train_two_tower.py`

### Theory

A Two-Tower model learns to embed **users** and **items** into the *same* vector space such that users are close to items they like. The "two towers" are two separate neural networks — one for users, one for items — that share a common output dimensionality.

```
User features:                      Item features:
  user_id embedding                   item_id embedding
  watch history                       genre embeddings
  avg_rating                          release year
        │                                   │
        ▼                                   ▼
  [User Tower MLP]                    [Item Tower MLP]
  512 → 256 → 128                     512 → 256 → 128
        │                                   │
        ▼                                   ▼
  User vector u ∈ ℝ¹²⁸              Item vector v ∈ ℝ¹²⁸
         │                                  │
         └──────────── dot(u, v) ───────────┘
                          │
                   similarity score
```

Both output vectors are **L2-normalised**, converting the dot product to a **cosine similarity** (range −1 to +1).

### Loss Function — In-Batch Sampled Softmax (InfoNCE)

The model is trained contrastively. For a batch of (user, positive_item) pairs:

```
For each user i in the batch:
  positive: the item user i actually watched
  negatives: all other items in the batch (in-batch negatives, ~255 samples)

Loss = -log( exp(dot(u_i, v_pos) / τ) / Σ_j exp(dot(u_i, v_j) / τ) )
```

Where `τ = 0.07` is the **temperature** — a lower temperature makes the distribution sharper and the task harder, forcing higher-quality representations.

This is called **InfoNCE loss** (Noise Contrastive Estimation). It is the same loss used in CLIP, SimCLR, and most modern self-supervised learning.

### Architecture Detail

```python
class TwoTowerModel(nn.Module):
    # User Tower
    UserTower:
        Embedding(num_users, 64)  → Linear(64+extra_feats, 512) → ReLU → BN
                                  → Dropout(0.2)
                                  → Linear(512, 256) → ReLU → BN
                                  → Dropout(0.2)
                                  → Linear(256, 128)
                                  → L2 Normalise

    # Item Tower (same structure)
    ItemTower:
        Embedding(num_items, 64)  → Linear(64+extra_feats, 512) → ReLU → BN
                                  → Linear(512, 256) → ReLU → BN
                                  → Linear(256, 128)
                                  → L2 Normalise
```

### Training Config

| Hyperparameter | Value |
|---|---|
| `embedding_dim` | 64 |
| `output_dim` | 128 |
| `hidden_dims` | [512, 256] |
| `dropout` | 0.2 |
| `learning_rate` | 1e-3 |
| `batch_size` | 256 |
| `num_epochs` | 30 |
| `temperature` | 0.07 |
| `early_stopping_patience` | 5 |

### How It's Used in Our Project

1. **Training** (`src/training/train_two_tower.py`): Run via Airflow DAG `model_training_pipeline.py` weekly. Logged to MLflow at `http://localhost:5000`.

2. **Embedding Generation** (`src/models/embeddings.py`): After training, the item tower is applied to every item in the catalogue to produce 128-dim embeddings. These are fed into FAISS for indexing.

3. **Inference**: At request time, the user tower produces a user embedding. FAISS searches for the nearest 500 item embeddings. The matching items are the Stage 1 candidates.

---

## 4. Model 2 — Matrix Factorization with BPR (Retrieval)

**File:** `src/models/matrix_factorization.py`
**Training:** `src/training/train_matrix_factorization.py`

### Theory

Matrix Factorisation (MF) decomposes the user-item interaction matrix `R` (rows = users, columns = items, cells = rating/watch) into the product of two low-rank matrices:

```
R ≈ U × Iᵀ

Where:
  U ∈ ℝ^(num_users × d)   — user embedding matrix
  I ∈ ℝ^(num_items × d)   — item embedding matrix
  d = embedding dimension  — typically 64 or 128

Predicted score for (user u, item i):
  ŷ_ui = u_u · i_i + b_u + b_i + b_global
```

`b_u`, `b_i` are **bias terms** that capture the baseline popularity of an item or the tendency of a user to rate high/low regardless of the specific match.

### Loss Function — Bayesian Personalised Ranking (BPR)

Instead of treating this as a regression problem (predict exact rating), BPR frames it as a **ranking problem**:

> For user `u`, the model should rank positive item `i` higher than unobserved item `j`.

```
BPR Loss = -Σ log(σ(ŷ_ui − ŷ_uj)) + λ||Θ||²

Where:
  σ = sigmoid function
  ŷ_ui = predicted score for (user, positive item)
  ŷ_uj = predicted score for (user, randomly sampled negative item)
  λ||Θ||² = L2 regularization on embeddings
```

This is a **pairwise loss** — each training sample is a *triple* (user, positive_item, negative_item) rather than a (user, item, rating) tuple.

### Why BPR Over MSE?

- MSE requires knowing the true rating — but most interactions are implicit (clicks, watches), not explicit ratings
- BPR only requires knowing "did the user interact with this item?" (binary)
- BPR directly optimises the ranking quality, which is what we actually care about (not the exact predicted score)

### Architecture

```python
class MatrixFactorization(nn.Module):
    U = Embedding(num_users, embedding_dim=128)
    I = Embedding(num_items, embedding_dim=128)
    b_u = Embedding(num_users, 1)  # user bias
    b_i = Embedding(num_items, 1)  # item bias
    b_global = Parameter(scalar)

    def forward(user_id, item_id):
        score = dot(U[user_id], I[item_id]) + b_u[user_id] + b_i[item_id] + b_global
        return score
```

### How It's Used in Our Project

- Serves as the **alternative retrieval model** in A/B testing (variant: `matrix_factorization`)
- Simpler and faster to train than Two-Tower
- Item embeddings (`I`) are indexed in FAISS just like Two-Tower embeddings
- A/B test (`ranking_model` experiment) routes 33% of traffic to this model

---

## 5. Model 3 — LightGBM LambdaRank (Ranking)

**File:** `src/models/ranking_model.py`
**Training:** `src/training/train_ranking.py`

### Theory: Gradient Boosted Decision Trees

LightGBM is a **Gradient Boosted Decision Tree (GBDT)** framework. GBDTs build an ensemble of decision trees sequentially, where each tree corrects the errors of the previous ones.

```
F(x) = Σ_{t=1}^{T} f_t(x)

Where:
  F(x) = final prediction
  f_t(x) = t-th decision tree (weak learner)
  T = 500 trees in our config

Each tree is fit to the negative gradient (pseudo-residuals) of the loss:
  r_i = -∂L(y_i, F(x_i)) / ∂F(x_i)
```

**LightGBM specifically** uses:
- **Leaf-wise tree growth** (grows the leaf with the highest gain first) — deeper, more accurate trees compared to level-wise growth
- **Gradient-based One-Side Sampling (GOSS)** — keeps all large-gradient samples, randomly samples small-gradient ones (faster without accuracy loss)
- **Exclusive Feature Bundling (EFB)** — bundles mutually exclusive features to reduce feature count
- **Histogram-based splits** — bins continuous features into 256 buckets for fast split finding

### Theory: LambdaRank Objective

Standard GBDT minimises pointwise losses (MSE, log-loss). But for ranking, we want to directly optimise NDCG (see Section 18). The problem: NDCG is not differentiable. LambdaRank solves this with a clever trick:

```
Instead of computing gradients from a loss function,
LambdaRank directly defines the gradient (lambda) for each pair (i, j):

λ_ij = |ΔNDCG_ij| × σ(s_j − s_i)
                  ╰── sigmoid of score diff
         ╰───────── magnitude of NDCG change if items i,j are swapped

λ_i = Σ_j λ_ij − Σ_j λ_ji
      ╰ push i up   ╰ push i down
```

The model learns: "which items should be pushed higher to maximally improve NDCG?" This makes LambdaRank the most principled approach for learning-to-rank.

### The 12 Ranking Features

Our ranker uses 12 hand-crafted features that capture different signals:

| # | Feature | Source | Signal |
|---|---------|--------|--------|
| 1 | `user_item_similarity` | Two-Tower cosine | Retrieval-stage relevance score |
| 2 | `item_popularity_score` | Redis feature store | Global watch count (log-normalized) |
| 3 | `item_avg_rating` | Redis feature store | Average user rating (1–5, normalised 0–1) |
| 4 | `item_recency` | Redis feature store | Movie release year (normalised) |
| 5 | `item_genre_count` | Item metadata | Number of genres / 5 |
| 6 | `user_avg_rating` | Redis feature store | User's historical rating mean |
| 7 | `user_watch_count_norm` | Redis feature store | User's total watches (log-normalized) |
| 8 | `user_genre_affinity` | Derived | user_avg_rating × item_popularity — proxy for preference alignment |
| 9 | `hour_sin` | Request timestamp | sin(2π × hour/24) — periodic time encoding |
| 10 | `hour_cos` | Request timestamp | cos(2π × hour/24) — periodic time encoding |
| 11 | `dow_sin` | Request timestamp | sin(2π × day_of_week/7) — day-of-week cycle |
| 12 | `dow_cos` | Request timestamp | cos(2π × day_of_week/7) — day-of-week cycle |

**Why cyclical encoding for time?** If you encode hour 23 as 23 and hour 0 as 0, the model sees them as very different — but they are adjacent in time. Sin/cos encoding wraps correctly: hour 23 and hour 0 are close in cyclical space.

### Configuration

```python
LightGBMRanker(
    objective="lambdarank",
    n_estimators=500,
    max_depth=6,          # prevents overfitting (documented as 63, capped at 6)
    learning_rate=0.05,
    num_leaves=31,        # 2^max_depth limit
    min_child_samples=20,
)
```

### How It's Used in Our Project

1. **Training**: Takes output of Stage 1 (500 candidates per user) + their 12 features, trains on historical click/watch labels
2. **Inference** (`recommender.py → _rank_candidates()`): Builds feature matrix (500×12), runs `lgbm_ranker.predict()`, returns sorted scores
3. **Model artifact**: Saved as `data/models/ranking_lgbm.lgb`, loaded at service startup

---

## 6. Model 4 — Deep Neural Ranker (Ranking)

**File:** `src/models/ranking_model.py`

### Theory

The Deep Neural Ranker is a fully connected neural network for ranking. Unlike LightGBM, DNNs can learn **non-linear feature interactions** automatically — there is no need to manually engineer features like `user_genre_affinity`.

### Architecture

```
Input: 12 ranking features  →  [12]

Cross layer (explicitly models 2nd-order interactions):
  x_cross = x₀ · xᵀ · w + b + x   →  [12]
  (keeps quadratic feature crosses explicit before deep layers)

Deep layers:
  Linear(12, 256) → BatchNorm → ReLU → Dropout(0.3)
  Linear(256, 128) → BatchNorm → ReLU → Dropout(0.3)
  Linear(128, 64)  → BatchNorm → ReLU → Dropout(0.3)
  Linear(64, 32)   → BatchNorm → ReLU

Output:
  Linear(32, 1) → Sigmoid → score ∈ [0, 1]
```

The **cross layer** is inspired by Google's DCN (Deep & Cross Network) paper. It explicitly captures feature interactions of the form `x_i × x_j` without requiring the deep network to rediscover them through many layers.

### Loss Function

Binary cross-entropy with **class weighting** for the click imbalance problem:
```
L = -(w_pos × y × log(ŷ) + w_neg × (1−y) × log(1−ŷ))

Where:
  w_pos = num_negative / (num_positive + num_negative)   (up-weight rare clicks)
  w_neg = num_positive / (num_positive + num_negative)
  y = 1 if user clicked/watched, 0 otherwise
```

In typical recommendation data, only ~2–5% of impressions result in a click. Without weighting, the model learns to always predict "no click" and achieves 95% accuracy — completely useless. The weight balancing forces the model to treat positives as equally important.

### Hybrid Mode

In production, the two rankers can be blended:
```python
final_score = 0.6 × lgbm_score + 0.4 × dnn_score
```

This "ensemble" approach captures both the feature-engineering precision of LightGBM and the interaction-modelling power of the DNN.

### How It's Used in Our Project

- Saved as `data/models/ranking_dnn.pt` (PyTorch state dict)
- Loaded optionally alongside LightGBM
- The A/B testing engine can route the `hybrid` variant to the blended prediction

---

## 7. Vector Search with FAISS

**File:** `src/vector_search/faiss_index.py`

### Theory: Approximate Nearest Neighbour (ANN) Search

After training the Two-Tower model, every item in the catalogue has a 128-dimensional embedding. At query time, we want to find the `K` items whose embedding is nearest to the user's embedding.

**Exact search** using brute-force cosine similarity over millions of items would take seconds. **FAISS** (Facebook AI Similarity Search) provides highly optimised ANN indexes that trade a small amount of recall for massive speed gains.

### Index Types

FAISS offers several index types with different speed/accuracy trade-offs:

#### 1. FlatIP (Exact Search)
```
IndexFlatIP(d)   — brute force inner product

Complexity: O(N × d)
Recall: 100% (exact)
Latency: slow (scales linearly with N)
Use case: evaluation baseline, datasets < 100K
```

#### 2. IVFFlat (Inverted File Index)
```
Step 1 — Train K-means on embeddings to get C cluster centroids
Step 2 — Assign each embedding to its nearest centroid (inverted lists)

At query time:
  1. Find nprobe (= 10) nearest centroids to query vector
  2. Search only the items in those C lists

Complexity: O(nprobe × (N/C) × d)
Recall: ~95% with nprobe=10
Speed: ~10× faster than Flat
```

#### 3. HNSW (Hierarchical Navigable Small World) — **Production Choice**
```
Data structure: multi-layer graph
  - Bottom layer: all nodes fully connected neighbourhood
  - Higher layers: progressively fewer nodes (exponential thinning)

At query time:
  1. Enter from a single node on the top layer
  2. Greedily move to nearest neighbour at each layer
  3. Descend to lower layers until bottom
  4. Precise search around the greedy landing point

Complexity: O(log N) — nearly constant with N
Recall: ~97% with efSearch=64
Speed: ~100× faster than Flat, no training required
Key params: M=32 (connections per node), efConstruction=200, efSearch=64
```

### How It's Used in Our Project

```python
# Build (training time)
fi = FAISSIndex(embedding_dim=128, index_type="HNSW")
fi.build(item_embeddings, item_ids)     # 100 items in seed; millions in production
fi.save(Path("/app/data/faiss_index"))  # writes index_hnsw.faiss + id_mapping.npy

# Load (service startup)
fi.load(Path("/app/data/faiss_index"))

# Query (per request, Stage 1)
results = fi.search(user_embedding, top_k=500)
# returns [(item_id, cosine_score), ...]
```

The `id_mapping.npy` file stores bidirectional mappings:
- `id_to_entity`: FAISS integer position → real movie ID string
- `entity_to_id`: real movie ID string → FAISS integer position

This indirection is necessary because FAISS only natively handles integer IDs.

---

## 8. Feature Store (Online & Offline)

**File:** `src/features/feature_store.py`

### Theory: Why a Feature Store?

A **feature store** is a central repository for storing, serving, and sharing features for ML models. It solves a critical MLOps challenge: the **training-serving skew** problem.

```
Without Feature Store:
  Training: compute features from historical data in batch
  Serving:  recompute features from live data in real-time
  Problem:  inconsistent computations → model underperforms in production

With Feature Store:
  Training: read features from offline store (e.g., Parquet)
  Serving:  read same features from online store (e.g., Redis)
  Benefit:  exact same feature logic used both at train and serve time
```

### Online Feature Store (Redis)

Redis is used as the online store because it offers sub-millisecond reads with O(1) complexity — critical for the <500ms SLA.

#### Data Structures

```
# User features — Redis Hash
HGET user:{user_id}:features user_watch_count_7d     → "42"
HGET user:{user_id}:features user_avg_rating_30d     → "3.8"
HGET user:{user_id}:features user_genre_embedding    → "[0.12, -0.34, ...]" (JSON)

# Item features — Redis Hash
HGET item:{item_id}:features movie_popularity_score  → "0.87"
HGET item:{item_id}:features movie_avg_rating        → "4.2"
HGET item:{item_id}:features movie_genre_primary     → "Action"

# Trending — Sorted Set (score = popularity × recency)
ZREVRANGE trending:movies 0 49    → ["86", "29", "20", ...] (movie IDs, desc order)
ZINCRBY  trending:movies 1.0 "86" → increment score on each watch event

# Recommendation cache — String (avoids recomputing for repeat requests)
GET  recs:{user_id}   → '[{"movie_id":"86",...}, ...]'  (JSON, 10-min TTL)
SET  recs:{user_id}   → '...'  EX 600

# User embeddings — Binary (numpy float32 bytes)
GET  user:{user_id}:embedding → <binary blob>
SET  user:{user_id}:embedding → <binary blob>  EX 604800 (7 days)
```

#### Key Methods

```python
# Store item metadata
feature_store.set_item_features(item_id, {"movie_popularity_score": "0.87", ...})
feature_store.bulk_set_item_features({item_id: features_dict, ...})

# Trending leaderboard
feature_store.update_trending_score(item_id, increment=1.0)   # on every watch
feature_store.get_trending_items(limit=50)                     # for /trending endpoint

# User personalisation
feature_store.update_user_embedding(user_id, embedding_np)    # after model update
feature_store.get_user_embedding(user_id) → np.ndarray        # at inference time

# Caching
feature_store.get_cached_recommendations(user_id)             # check before recomputing
feature_store.cache_recommendations(user_id, item_ids)        # store after computing
```

### Offline Feature Store (Feast + Parquet)

For training, features are materialised in batches and stored as Parquet files:
- `data/features/user_features.parquet` — historical user statistics
- `data/features/item_features.parquet` — historical item statistics
- `data/datasets/processed/movies.parquet` — movie metadata (title, genres, year)

**Feast** (Feature Store framework) manages point-in-time correct feature retrieval for training — ensuring that training samples only use features that would have been available at the time of the interaction (no data leakage).

---

## 9. Real-Time Streaming with Apache Kafka

**Files:** `streaming/kafka_producers/event_producer.py`, `streaming/kafka_consumers/event_consumer.py`
**Service:** `services/event_service/main.py`

### Theory: Event Streaming

In a recommendation system, user behaviour must update the model's inputs in near real-time. If a user binge-watches action movies, the system should know about it within seconds — not in tomorrow's batch job. Apache Kafka enables this with **event streaming**.

```
Traditional Batch Processing:
  User action → Database → Nightly ETL job → Feature update → Model uses stale data

Event Streaming with Kafka:
  User action → Kafka → Consumer → Real-time feature update → Model uses fresh data
  Latency: seconds, not hours
```

### Kafka Core Concepts

| Concept | Definition | Our Use |
|---------|-----------|---------|
| **Topic** | Named stream of messages | `user-events`, `feature-updates` |
| **Partition** | Ordered log within a topic | `user-events` has 6 partitions |
| **Producer** | Writes messages to topics | Event Service → Kafka |
| **Consumer** | Reads messages from topics | Kafka Consumer → Redis |
| **Consumer Group** | Multiple consumers sharing partition load | `recommendation-consumers` |
| **Offset** | Position of a message in a partition | Manual commits after batch of 100 |

### Event Types

```
watch_movie   {user_id, item_id, duration_sec}
              → Update user_watch_count_7d in Redis
              → Increment trending:movies sorted set score
              → Invalidate user's recommendation cache

click_movie   {user_id, item_id}
              → Update user_click_count_24h
              → Update item_click_rate_24h

rate_movie    {user_id, item_id, rating}
              → Update user_avg_rating_30d
              → Update item_avg_rating

search_movie  {user_id, query}
              → Update user's genre preference embedding
```

### Producer Configuration

```python
KafkaEventProducer(
    bootstrap_servers="kafka:9092",
    acks="all",               # wait for all replicas to acknowledge
    idempotent=True,          # exactly-once delivery (no duplicate events)
    compression_type="lz4",   # fast compression, reduces network overhead
    linger_ms=5,              # batch messages up to 5ms for throughput
)
```

**Idempotent delivery** prevents duplicate events if the producer retries on network failure. With `acks="all"`, a message is only considered delivered once all in-sync replicas have written it — this is the strongest durability guarantee.

### Consumer Architecture

```python
KafkaEventConsumer(
    group_id="recommendation-consumers",
    auto_offset_reset="latest",   # process only new events (not history)
    enable_auto_commit=False,     # manual offset commits for at-least-once semantics
)

# Batching for efficiency:
batch = []
while running:
    msg = consumer.poll(timeout=1.0)
    if msg:
        batch.append(msg)
    if len(batch) >= 100 or time_since_last_commit > 5s:
        process_batch(batch)       # update Redis in pipeline
        consumer.commit()          # mark offset as processed
        batch = []
```

**Manual offset commits** ensure: if the process crashes mid-batch, it re-reads the uncommitted messages on restart (at-least-once processing). Features are idempotent (setting to a new value is safe to replay), so this is acceptable.

### Partitioning Strategy

Events are keyed by `user_id`:
```python
producer.produce(topic="user-events", key=user_id, value=event_json)
```

This guarantees all events from the same user land in the same partition, preserving order for per-user feature updates (e.g., rating history).

---

## 10. A/B Testing & Experimentation

**File:** `src/experimentation/ab_testing.py`

### Theory: Why A/B Test ML Models?

When you deploy a new recommendation model, you cannot know in advance whether it will outperform the current one. A/B testing solves this by **running both in parallel on real traffic**, then measuring which produces better outcomes.

```
Traffic → Hash(user_id) → Variant A (33%) → Two-Tower retrieval
                        → Variant B (34%) → Two-Tower retrieval
                        → Variant C (33%) → Matrix Factorization
                             ↓
   Measure: Click-Through Rate (CTR) = clicks / impressions
            Watch Completion Rate
            Session Length
```

### Deterministic Hashing Assignment

The variant must be **sticky** — the same user must always see the same variant. Otherwise:
- Users who flip between variants have inconsistent experiences
- Measurements are polluted (a user's history in variant A contaminates their behaviour in variant B)

```python
def get_variant(user_id, experiment_name):
    key = f"{user_id}:{experiment_name}"
    hash_val = int(md5(key.encode()).hexdigest(), 16)
    bucket = hash_val % 100   # 0–99
    # Traffic split [33, 34, 33] → cumulative [33, 67, 100]
    if bucket < 33:   return "matrix_factorization"
    if bucket < 67:   return "two_tower"
    return "hybrid"
```

MD5 is used purely for its deterministic distribution properties — not for security. The XOR of `user_id` + `experiment_name` in the key ensures independent assignments across experiments for the same user.

### Current Experiment

```python
ab_engine.register_experiment(
    name="ranking_model",
    variants=["matrix_factorization", "two_tower", "hybrid"],
    traffic_split=[0.33, 0.34, 0.33],
)
```

### Metrics (Redis-backed counters)

```
ab:{experiment}:{variant}:impressions   → Counter
ab:{experiment}:{variant}:clicks        → Counter
ab:{experiment}:{variant}:watches       → Counter

CTR = clicks / impressions

Tracked via: POST /ab-test/track
Retrieved via: GET /ab-test/assignment/{user_id}
```

### Statistical Significance

In practice, before shipping the winning variant to 100% of traffic, you need to verify the CTR difference is statistically significant. This requires:
- **Minimum sample size**: calculated from desired effect size, α (Type I error rate), β (Type II error rate)
- **p-value < 0.05** (or typically < 0.01 for production decisions): the difference is not due to chance
- **Duration**: typically 2+ weeks to account for day-of-week effects

This statistical analysis layer is not yet implemented in the codebase — a natural next step would be adding `scipy.stats.chi2_contingency` or Bayesian A/B testing (`pymc`).

---

## 11. MLflow — Experiment Tracking

**Service:** `streammind-mlflow` at `http://localhost:5000`
**Backend:** SQLite at `/mlflow/mlflow.db` (configurable to PostgreSQL)
**Artifact Store:** Docker volume `mlflow_artifacts`

### Theory: Why Track Experiments?

ML experimentation produces dozens of model versions with different hyperparameters, datasets, and architectures. Without tracking:
- "Which model is currently in production?"
- "What learning rate gave the best NDCG@10?"
- "Did changing dropout from 0.2 to 0.3 help?"

These questions become unanswerable. MLflow provides a **centralised registry** for everything.

### What MLflow Tracks

```
Run (one training job):
├── Parameters (hyperparams):
│     learning_rate=0.001, batch_size=256, embedding_dim=128, ...
├── Metrics (logged at each epoch):
│     train_loss=0.34, val_ndcg@10=0.42, recall@50=0.71, ...
├── Tags:
│     model_type=two_tower, dataset_version=2024-01-15, ...
└── Artifacts:
      model.pt          (PyTorch checkpoint)
      lgbm_ranker.lgb   (LightGBM model)
      embeddings.npy    (item embedding matrix)
      confusion_matrix.png
```

### Integration in Our Project

Training scripts log all metrics automatically:

```python
# src/training/train_two_tower.py
with mlflow.start_run():
    mlflow.log_params({"lr": 1e-3, "epochs": 30, ...})
    for epoch in range(epochs):
        train_loss = train_epoch(...)
        metrics = evaluate(val_set)
        mlflow.log_metric("train_loss", train_loss, step=epoch)
        mlflow.log_metric("ndcg@10", metrics["ndcg@10"], step=epoch)
    mlflow.pytorch.log_model(model, "two_tower_model")
```

### Model Registry

After training, models are registered:
```
Model Registry:
  "two-tower-retrieval"      → Staging → Production
  "lgbm-ranker"              → Staging → Production
```

The Airflow deployment DAG (`model_deployment_pipeline.py`) promotes "Staging" to "Production" and triggers a rolling restart of the recommendation service.

### Access

Open `http://localhost:5000` in your browser to see all experiments, compare runs side-by-side, and download artifacts.

---

## 12. Apache Airflow — Pipeline Orchestration

**Service:** `streammind-airflow-webserver` at `http://localhost:8080` (admin/admin)
**Profile:** `docker compose --profile airflow up`

### Theory: Why Orchestrate?

A recommendation system requires many jobs running on schedules:
- Download new movie data daily
- Recompute trending scores hourly
- Retrain the Two-Tower model weekly
- Regenerate FAISS embeddings after retraining

Without orchestration, you would run these as cron jobs and manually manage:
- Failures and retries
- Dependencies ("don't run embedding generation before training finishes")
- Execution history and alerting

**Apache Airflow** solves this with **DAGs (Directed Acyclic Graphs)** — Python code that defines tasks and their dependencies.

### DAGs in Our Project

**File:** `pipelines/airflow/dags/`

#### 1. `daily_data_pipeline.py` — Daily at 2 AM
```
download_raw_data
      ↓
validate_schema
      ↓
preprocess_features
      ↓
store_to_parquet
```

#### 2. `feature_generation_pipeline.py` — Daily at 3 AM
```
load_interactions_parquet
      ↓
compute_user_stats ──── compute_item_stats
      └───────────┬───────────┘
                  ↓
         materialise_to_redis
                  ↓
         materialise_to_parquet
```

#### 3. `embedding_generation_pipeline.py` — Daily at 4 AM (after training)
```
load_trained_two_tower_model
              ↓
generate_item_embeddings (all items)
              ↓
build_faiss_index
              ↓
save_index_to_volume ──── update_redis_item_features
```

#### 4. `model_training_pipeline.py` — Weekly Sunday at 1 AM
```
prepare_training_data
        ↓
train_two_tower  ──── train_matrix_factorization
        └────────┬────────┘
                 ↓
        evaluate_retrieval (Hit Rate@K, Recall@K)
                 ↓
         train_lgbm_ranker ──── train_dnn_ranker
                 ↓
        evaluate_ranking (NDCG@5/10/20)
                 ↓
        register_to_mlflow
```

#### 5. `model_deployment_pipeline.py` — On-demand (triggered)
```
promote_model_in_registry (Staging → Production)
              ↓
build_new_recommendation_service_container
              ↓
rolling_restart_kubernetes  (zero-downtime)
              ↓
run_smoke_tests
              ↓
notify_slack
```

### DAG Definition Example

```python
# model_training_pipeline.py (simplified)
with DAG("model_training", schedule="@weekly",
         default_args={"retries": 2, "retry_delay": timedelta(minutes=5)}):

    prepare_data = PythonOperator(task_id="prepare_data", python_callable=...)
    train_tt     = PythonOperator(task_id="train_two_tower", python_callable=...)
    evaluate     = PythonOperator(task_id="evaluate", python_callable=...)
    register     = PythonOperator(task_id="register_mlflow", python_callable=...)

    prepare_data >> train_tt >> evaluate >> register
```

The `>>` operator defines execution order. Airflow handles retry, timeout, alerting, and UI visualisation automatically.

---

## 13. Monitoring with Prometheus & Grafana

**Prometheus:** `http://localhost:9090`
**Grafana:** `http://localhost:3001` (admin/admin)
**Config:** `monitoring/prometheus/prometheus.yml`, `monitoring/grafana/dashboards/`

### Theory: Observability

A recommendation system can degrade silently — models can drift, Redis can fill up, Kafka can lag. You need **continuous monitoring** to detect issues before users notice.

**The three pillars of observability:**
- **Metrics** — numerical measurements over time (latency, error rate, cache hit %)
- **Logs** — structured records of events (structured JSON via `structlog`)
- **Traces** — end-to-end request path with timings (OpenTelemetry, optional)

### Prometheus Architecture

Prometheus is a **pull-based** metrics system. It periodically scrapes HTTP endpoints that expose metrics in a text format:

```
# HELP recommendation_latency_seconds End-to-end recommendation latency
# TYPE recommendation_latency_seconds histogram
recommendation_latency_seconds_bucket{le="0.05"} 1423
recommendation_latency_seconds_bucket{le="0.1"}  1891
...
recommendation_latency_seconds_sum 312.4
recommendation_latency_seconds_count 1923
```

```
# prometheus.yml scrape configuration:
scrape_configs:
  - job_name: recommendation-service
    static_configs:
      - targets: ["recommendation-service:8000"]
    metrics_path: /metrics
    scrape_interval: 15s
```

### Metrics Exposed by Recommendation Service

**File:** `services/recommendation_service/main.py`

```python
# Latency histogram (buckets: 10ms, 50ms, 100ms, 250ms, 500ms, 1s, 2.5s, 5s)
RECOMMENDATION_LATENCY = Histogram(
    "recommendation_latency_seconds",
    "End-to-end recommendation pipeline latency"
)

# Request counter with labels for slicing
RECOMMENDATIONS_SERVED = Counter(
    "recommendations_served_total",
    "Total recommendations served",
    ["model_variant", "cache_hit"]   # label dimensions
)

# Sub-stage latencies
CANDIDATE_GEN_LATENCY = Histogram("candidate_generation_latency_seconds", ...)
RANKING_LATENCY = Histogram("ranking_latency_seconds", ...)

# Concurrency gauge
ACTIVE_REQUESTS = Gauge("active_requests", "Active requests being processed")
```

### Grafana Dashboards

Grafana queries Prometheus using **PromQL** (Prometheus Query Language):

```promql
# p50 and p99 recommendation latency (last 5 minutes)
histogram_quantile(0.50, rate(recommendation_latency_seconds_bucket[5m]))
histogram_quantile(0.99, rate(recommendation_latency_seconds_bucket[5m]))

# Cache hit rate
rate(recommendations_served_total{cache_hit="True"}[5m])
/ rate(recommendations_served_total[5m])

# Requests per second by model variant
rate(recommendations_served_total[1m])

# Kafka consumer lag (via kafka-exporter)
kafka_consumergroup_lag{topic="user-events"}
```

**Dashboard panels** (`monitoring/grafana/dashboards/recommendation_dashboard.json`):
- Recommendation latency (p50 / p99) over time
- Cache hit rate %
- Requests per minute by model variant
- NDCG@10 and Recall@50 (from training runs)
- Infrastructure: Redis memory %, Kafka consumer lag, PostgreSQL connections

---

## 14. REST API Service (FastAPI)

**File:** `services/recommendation_service/main.py`
**Schemas:** `services/recommendation_service/schemas.py`
**Port:** 8000

### Technology: FastAPI

FastAPI is an asynchronous Python web framework based on ASGI (Asynchronous Server Gateway Interface). It is:
- **Fast**: comparable to Node.js and Go for I/O-bound workloads due to `asyncio`
- **Type-safe**: uses Python type hints + Pydantic for automatic request/response validation
- **Self-documenting**: auto-generates OpenAPI spec at `/docs` and `/redoc`

### Endpoints

| Method | Path | Purpose | Response |
|--------|------|---------|----------|
| `POST` | `/recommend` | Full two-stage recommendation pipeline | `RecommendResponse` |
| `GET` | `/user/{user_id}/recommendations` | Fetch recommendations (GET-friendly) | `RecommendResponse` |
| `GET` | `/trending` | Top-N trending movies from Redis | `TrendingResponse` |
| `GET` | `/health` | Service health + FAISS status + Redis ping | `HealthResponse` |
| `GET` | `/metrics` | Prometheus metrics text format | plain text |
| `GET` | `/ab-test/assignment/{user_id}` | Variant for each active experiment | JSON |
| `POST` | `/ab-test/track` | Track impression/click for A/B analysis | JSON |
| `GET` | `/user/{user_id}/history` | Recently watched items | JSON |

### Request Schemas (Pydantic)

```python
class RecommendRequest(BaseModel):
    user_id: str = Field(..., description="User identifier")
    limit: int = Field(default=20, ge=1, le=100)       # 1 to 100
    context: dict[str, Any] = Field(default_factory=dict)
    exclude_watched: bool = True

class MovieRecommendation(BaseModel):
    movie_id: str
    title: str = ""
    genres: list[str] = []
    year: Optional[int] = None
    score: float = Field(ge=0.0, le=1.0)
    popularity_score: float = 0.0
    avg_rating: float = 3.5
    reason: str = ""

class RecommendResponse(BaseModel):
    user_id: str
    recommendations: list[MovieRecommendation]
    model_variant: str             # A/B test variant
    latency_ms: float
    cache_hit: bool
```

### Middleware

```python
# CORS: allow all origins (for frontend at localhost:3000)
app.add_middleware(CORSMiddleware, allow_origins=["*"], ...)

# Gzip: compress responses > 1KB
app.add_middleware(GZipMiddleware, minimum_size=1000)

# Request timing middleware (custom)
@app.middleware("http")
async def track_metrics(request, call_next):
    ACTIVE_REQUESTS.inc()
    start = time.perf_counter()
    response = await call_next(request)
    ACTIVE_REQUESTS.dec()
    log.debug("request_completed", duration_ms=round((time.perf_counter()-start)*1000, 2))
    return response
```

### Service Lifecycle

FastAPI uses `lifespan` context managers for startup/shutdown:

```python
@asynccontextmanager
async def lifespan(app):
    # Startup:
    feature_store = FeatureStoreClient(...)
    engine = RecommendationEngine(...)
    await engine.initialize()   # loads FAISS, LightGBM, movie metadata
    yield
    # Shutdown:
    engine.cleanup()
```

This ensures resources are properly initialised once at startup and released gracefully on shutdown (e.g., Kubernetes rolling updates).

---

## 15. Frontend (React + TypeScript)

**Files:** `frontend/src/`
**Port:** 3000 (served by nginx inside Docker)
**Built with:** React 18, TypeScript, Tailwind CSS, Recharts, Lucide React

### Architecture

The frontend is a **Single Page Application (SPA)** — all routing, rendering, and state management happens in the browser. The nginx container serves the static build (`npm run build` output) and proxies API requests.

### Component Structure

```
App.tsx                     ← Root: tab navigation + user ID selector
├── RecommendationGrid.tsx  ← "For You" tab: fetches + displays recommendations
│   └── MovieCard.tsx       ← Individual movie card with click/like tracking
├── AdminDashboard.tsx      ← "Dashboard" tab: health + A/B metrics + charts
│   └── MetricsChart.tsx    ← Recharts wrapper for line/bar charts
└── services/api.ts         ← All HTTP calls (Axios), TypeScript interfaces
```

### Type-Safe API Layer (`services/api.ts`)

```typescript
export interface Movie {
  movie_id: string;
  title: string;
  genres: string[];
  year?: number;
  score: number;            // 0–1 from the ranker
  popularity_score?: number;
  avg_rating?: number;
}

export async function getRecommendations(userId: string, numRecs = 20): Promise<RecommendResponse> {
  const { data } = await api.post<RecommendResponse>("/recommend", {
    user_id: userId,
    limit: numRecs,
  });
  return data;
}

export async function getTrending(limit = 20): Promise<TrendingResponse> {
  const { data } = await api.get<TrendingResponse>("/trending", { params: { limit } });
  return data;
}
```

### Event Tracking

Every click and rating sends an event to the Event Service, which flows through Kafka → Consumer → Redis updates:

```typescript
// MovieCard.tsx
const handleClick = async () => {
  await trackEvent("click_movie", userId, movie.movie_id, { rank });  → POST /events
};
const handleLike = async () => {
  await trackEvent("rate_movie", userId, movie.movie_id, { rating: 5 }); → POST /events
};
```

### nginx Configuration

```nginx
# frontend/nginx.conf
location / {
    root /usr/share/nginx/html;
    try_files $uri /index.html;   # SPA routing: all 404s serve index.html
}
```

The `try_files $uri /index.html` is essential for SPAs — without it, refreshing `/trending` would return a 404 from nginx instead of letting React Router handle it.

---

## 16. Containerisation & Infrastructure (Docker + Kubernetes)

### Docker Multi-Stage Builds

**Frontend** (`mlops/docker/Dockerfile.frontend`):
```dockerfile
# Stage 1: Build (Node 18)
FROM node:18-alpine AS builder
WORKDIR /app
COPY package.json ./
RUN npm install --legacy-peer-deps && npm install ajv@8 --legacy-peer-deps
COPY . .
RUN npm run build                  # outputs to /app/build

# Stage 2: Serve (nginx ~25MB instead of Node ~400MB)
FROM nginx:1.25-alpine
COPY --from=builder /app/build /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/streammind.conf
EXPOSE 3000
```

Multi-stage builds keep the production image small (~25MB instead of ~400MB) by discarding the build toolchain (Node, npm, all dev dependencies) and only shipping the compiled static assets.

**Recommendation Service** (`mlops/docker/Dockerfile.recommendation`):
```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.service.txt .
RUN pip install --no-cache-dir -r requirements.service.txt
COPY src/ ./src/
COPY services/ ./services/
COPY streaming/ ./streaming/
CMD ["uvicorn", "services.recommendation_service.main:app",
     "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
```

`requirements.service.txt` is a **slim requirements file** — it excludes heavy training dependencies (PyTorch full, PySpark, Feast) that are only needed during training, keeping the image size manageable.

### Docker Compose Services Summary

```yaml
services:
  postgres:         port 5432  # metadata, Airflow scheduler DB
  redis:            port 6379  # online feature store, caching
  zookeeper:        port 2181  # Kafka cluster coordination
  kafka:            port 9092  # event streaming
  kafka-ui:         port 8090  # Kafka topic browser
  mlflow:           port 5000  # experiment tracking UI
  recommendation:   port 8000  # main recommendation API
  event-service:    port 8001  # event ingestion endpoint
  frontend:         port 3000  # React SPA (nginx)
  prometheus:       port 9090  # metrics collection
  grafana:          port 3001  # monitoring dashboards

  # Optional profiles
  airflow-webserver: port 8080  profile: airflow
  airflow-scheduler:            profile: airflow
  training-service:             profile: training
```

### Health Checks

Critical services define Docker health checks:
```yaml
recommendation:
  healthcheck:
    test: ["CMD", "curl", "-f", "http://localhost:8000/health"]
    interval: 30s
    timeout: 10s
    retries: 3
    start_period: 60s   # give time for FAISS index to load

redis:
  healthcheck:
    test: ["CMD", "redis-cli", "ping"]
    interval: 10s
```

Dependent services use `condition: service_healthy` to avoid starting before their dependencies are ready.

### Kubernetes Deployment

`mlops/kubernetes/deployment.yaml` — production-grade resource configuration:

```yaml
spec:
  replicas: 3                           # 3 pods for high availability
  strategy:
    type: RollingUpdate
    rollingUpdate:
      maxUnavailable: 1                 # never take more than 1 pod down
      maxSurge: 1                       # allow 1 extra pod during rollout

  template:
    spec:
      containers:
        - name: recommendation-service
          resources:
            requests: {cpu: "500m", memory: "1Gi"}   # guaranteed allocation
            limits:   {cpu: "2000m", memory: "4Gi"}  # hard cap
          livenessProbe:
            httpGet: {path: /health, port: 8000}
            initialDelaySeconds: 30
          readinessProbe:
            httpGet: {path: /health, port: 8000}
            initialDelaySeconds: 15    # only route traffic when ready
          volumeMounts:
            - name: model-store
              mountPath: /app/data
              readOnly: true           # models are read-only at serving time
```

---

## 17. Data Flow: End-to-End Request Lifecycle

This section traces a single recommendation request from browser to response.

```
[1] User opens http://localhost:3000 → For You tab
    Frontend: useEffect → getRecommendations("user_1", 20)
    HTTP POST http://localhost:8000/recommend
    Body: {"user_id": "1", "limit": 20}

[2] Nginx (port 3000) is irrelevant — API is direct to port 8000

[3] FastAPI /recommend endpoint receives request
    → Prometheus ACTIVE_REQUESTS.inc()
    → Pydantic validates body → RecommendRequest object
    → A/B engine: MD5("1:ranking_model") → "two_tower" variant

[4] RecommendationEngine.recommend("1", limit=20)

    [4a] Cache check:
         Redis GET recs:1 → MISS (first request)

    [4b] Stage 1 — Candidate Generation:
         Redis GET user:1:embedding → 128-dim float32 vector
         FAISS HNSW search(user_embedding, top_k=500)
         → returns [(movie_id, cosine_score), ...]  ~50ms

    [4c] Stage 2 — Ranking:
         For each of 500 candidates, read from Redis:
           item:{id}:features → popularity, rating, ...
         Build 500 × 12 feature matrix
         lgbm_ranker.predict(feature_matrix) → 500 scores  ~100ms
         Sort descending → take top 20

    [4d] Enrich with metadata:
         For each of top 20 item_ids:
           movie_metadata.get(id, {}) → title, genres, year
           Build MovieRecommendation object

    [4e] Cache result:
         Redis SET recs:1 → JSON of 20 recs, EX 600

[5] Return RecommendResponse to Frontend
    {user_id: "1", recommendations: [...20 movies...], model_variant: "two_tower",
     latency_ms: 8.3, cache_hit: false}

[6] Frontend renders MovieCard × 20 in a grid

[7] User clicks "The Dark Knight"
    Frontend: handleClick() → trackEvent("click_movie", "1", "3", {rank: 5})
    HTTP POST http://localhost:8001/events
    Body: {event_type: "click_movie", user_id: "1", item_id: "3"}

[8] Event Service → Kafka produce("user-events", key="1", value=event_json)

[9] Kafka Consumer reads from topic "user-events"
    → Redis ZINCRBY trending:movies 1.0 "3"    (update trending score)
    → Redis HINCRBY user:1:features user_click_count_24h 1
    → Redis DEL recs:1                          (invalidate cache)

[10] Next visit: cache miss → fresh recommendation computed with updated features
```

Total latency target: **< 500ms** (typically 5–20ms with warm FAISS + Redis cache).

---

## 18. Evaluation Metrics

### Retrieval Metrics (Stage 1)

**Recall@K** — of all items the user would eventually interact with, what fraction are in the top-K candidates?

```
Recall@K = |relevant ∩ top_K| / |relevant|

Example: user watches 10 movies total, 7 are in FAISS top-500 → Recall@500 = 0.70
Target: Recall@500 ≥ 0.85 before proceeding to ranking
```

**Hit Rate@K** — binary version: did the top-K contain at least one relevant item?

```
Hit Rate@K = 1 if |relevant ∩ top_K| > 0 else 0
(averaged over users)
```

### Ranking Metrics (Stage 2)

**NDCG@K** (Normalised Discounted Cumulative Gain) — the gold standard for ranking quality. It rewards putting highly relevant items at the top of the list, with logarithmic discount for lower positions.

```
DCG@K = Σ_{i=1}^{K}  relevance_i / log₂(i + 1)

         position 1: divide by log₂(2)=1.0    (no discount)
         position 2: divide by log₂(3)=1.585  (slight discount)
         position 5: divide by log₂(6)=2.585  (moderate discount)
         position 10: divide by log₂(11)=3.46 (stronger discount)

IDCG@K = DCG@K of the ideal (perfectly sorted) ranking

NDCG@K = DCG@K / IDCG@K  ∈ [0, 1]
```

**Our targets:**
- NDCG@5 ≥ 0.35
- NDCG@10 ≥ 0.40
- NDCG@20 ≥ 0.45

**Precision@K** — what fraction of the top-K recommendations were relevant?

```
Precision@K = |relevant ∩ top_K| / K
```

**MRR** (Mean Reciprocal Rank) — for each user, what is the reciprocal of the rank of the first relevant item?

```
MRR = (1/|users|) × Σ_u  1 / rank_u(first relevant)
```

### Online Metrics (A/B Testing)

| Metric | Formula | Target |
|--------|---------|--------|
| CTR | clicks / impressions | > 5% |
| Watch Completion Rate | watch_duration / movie_duration | > 60% |
| Session Length | avg time in app | > 15 min |
| NDCG (implicit) | inferred from watch order | improvement vs baseline |

### The Evaluation Pipeline

```
src/training/train_ranking.py:
    X_test, y_test = build_test_features(test_interactions)
    y_pred = lgbm_ranker.predict(X_test)
    ndcg_scores = compute_ndcg(y_pred, y_test, K=[5, 10, 20])
    mlflow.log_metrics({"ndcg@5": ndcg_scores[5], "ndcg@10": ndcg_scores[10]})
```

---

## Quick Reference: Services & Ports

| Service | URL | Credentials |
|---------|-----|-------------|
| Frontend | http://localhost:3000 | — |
| Recommendation API | http://localhost:8000/docs | — |
| Event Service | http://localhost:8001/docs | — |
| MLflow | http://localhost:5000 | — |
| Grafana | http://localhost:3001 | admin / admin |
| Prometheus | http://localhost:9090 | — |
| Kafka UI | http://localhost:8090 | — |
| Airflow | http://localhost:8080 | admin / admin |

---

## Key Files Index

| Topic | File |
|-------|------|
| Two-Tower model | `src/models/two_tower.py` |
| Matrix Factorisation | `src/models/matrix_factorization.py` |
| LightGBM + DNN Ranker | `src/models/ranking_model.py` |
| Two-Tower training | `src/training/train_two_tower.py` |
| Ranking training | `src/training/train_ranking.py` |
| FAISS indexing | `src/vector_search/faiss_index.py` |
| Online feature store | `src/features/feature_store.py` |
| A/B testing engine | `src/experimentation/ab_testing.py` |
| Recommendation engine | `services/recommendation_service/recommender.py` |
| API endpoints | `services/recommendation_service/main.py` |
| API schemas | `services/recommendation_service/schemas.py` |
| Kafka producer | `streaming/kafka_producers/event_producer.py` |
| Kafka consumer | `streaming/kafka_consumers/event_consumer.py` |
| Airflow DAGs | `pipelines/airflow/dags/` |
| Prometheus config | `monitoring/prometheus/prometheus.yml` |
| Grafana dashboard | `monitoring/grafana/dashboards/recommendation_dashboard.json` |
| Docker Compose | `docker-compose.yml` |
| Kubernetes deployment | `mlops/kubernetes/deployment.yaml` |
| Frontend API client | `frontend/src/services/api.ts` |
| Seed data script | `seed_data.py` |
