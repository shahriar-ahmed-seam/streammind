# StreamMind Ultra – System Architecture

## Overview

StreamMind Ultra is a **production-grade, real-time AI recommendation platform** built for scale. The architecture mirrors industry systems at Netflix, YouTube, and TikTok, with two-stage retrieval + ranking, event-driven feature updates, and full MLOps tooling.

---

## High-Level Architecture

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                           USER-FACING LAYER                                  │
│                                                                              │
│   React Frontend (TypeScript + TailwindCSS)                                  │
│   ├── Recommendation Grid  (personalised for each user)                      │
│   ├── Trending Dashboard   (time-decayed popular items)                      │
│   └── Admin Dashboard      (latency charts, A/B test CTR, model health)     │
└─────────────────────────┬────────────────────────────────────────────────────┘
                          │ HTTPS / REST
┌─────────────────────────▼────────────────────────────────────────────────────┐
│                        API GATEWAY (NGINX Ingress)                           │
└──────┬─────────────────────────────────────┬─────────────────────────────────┘
       │                                     │
┌──────▼──────────────────┐   ┌──────────────▼─────────────────┐
│  Recommendation Service  │   │     Event Ingestion Service    │
│  (FastAPI + Prometheus)  │   │   (FastAPI → Kafka Producer)   │
│                          │   └───────────────┬────────────────┘
│  POST /recommend         │                   │ Confluent Kafka
│  GET  /trending          │   ┌───────────────▼────────────────┐
│  GET  /health            │   │     Kafka Consumer (Python)    │
│  GET  /metrics           │   │  • feature-updates topic       │
│  GET  /ab-test/...       │   │  • updates Redis feature store │
└──────┬──────────────────-┘   └────────────────────────────────┘
       │
       │  Two-Stage Pipeline
┌──────▼──────────────────────────────────────────────────────────────────────┐
│  STAGE 1 – Candidate Generation                                              │
│                                                                              │
│  ┌────────────────────────────┐   ┌─────────────────────────────────────┐    │
│  │  User Tower (PyTorch)      │   │  Item Tower (PyTorch)               │    │
│  │  • LayerNorm → Linear      │   │  • LayerNorm → Linear               │    │
│  │  • ReLU → Dropout          │   │  • ReLU → Dropout                   │    │
│  │  • L2-normalised 128d emb  │   │  • L2-normalised 128d emb           │    │
│  └────────────┬───────────────┘   └──────────────────┬──────────────────┘    │
│               │             Query                    │  FAISS HNSW Index     │
│               └──────────────────────────────────────► ANN Search (top-200) │
└─────────────────────────────────────────────────────────────────────────────┘
       │  200 candidate items
┌──────▼──────────────────────────────────────────────────────────────────────┐
│  STAGE 2 – Ranking                                                           │
│                                                                              │
│  ┌──────────────────────┐  ┌──────────────────────┐  ┌────────────────────┐  │
│  │  LightGBM LambdaRank │  │  Deep Neural Ranker  │  │  Ensemble Ranker   │  │
│  │  (LambdaRank, NDCG)  │  │  (MLP + CrossLayer)  │  │  (0.6 LGB+0.4 DNN) │  │
│  └──────────────────────┘  └──────────────────────┘  └────────────────────┘  │
│                                                                              │
│  12 ranking features: embedding cosine sim, user/item aggs, temporal       │
│  (hour sin/cos, day-of-week sin/cos), genre overlap, popularity score      │
└─────────────────────────────────────────────────────────────────────────────┘
       │  Top-20 ranked results
       ▼  → cache in Redis (TTL 600s) → return to user
```

---

## Data Flow

```
MovieLens 1M ──► preprocess ──► train/val/test Parquet
                                       │
                              ┌────────▼────────┐
                              │  Model Training  │
                              │  (Airflow DAG)   │
                              └────────┬────────┘
                                       │
                     ┌─────────────────┼──────────────────────┐
                     ▼                 ▼                      ▼
              TwoTowerModel     MatrixFactor.         RankingModel
              (InfoNCE loss)    (BPR loss)           (LambdaRank)
                     │
                     ▼
              Embeddings (.npy)
                     │
                     ▼
              FAISS HNSW Index ◄── rebuilt daily via Airflow
                     │
              Redis Online Store ◄── batch materialise daily
```

---

## Component Inventory

| Component | Technology | Purpose |
|-----------|-----------|---------|
| Retrieval model | PyTorch Two-Tower | User/item embedding, ANN stage 1 |
| Collaborative filtering | MF + NeuMF (BPR) | Alternative retrieval |
| Ranking model | LightGBM + DNN + Ensemble | Stage 2 re-ranking |
| ANN index | FAISS (HNSW) | Sub-millisecond embedding search |
| Online feature store | Redis 7 | Real-time user/item features + cache |
| Event streaming | Confluent Kafka | User interaction events |
| Feature pipeline | Airflow (daily) | Batch feature computation |
| Experiment tracking | MLflow | Model versioning + metrics |
| A/B testing | Custom hash-based | CTR comparison across variants |
| API layer | FastAPI + Prometheus | REST endpoints + metrics |
| Frontend | React 18 + TypeScript | User-facing UI + admin dashboard |
| Orchestration | Airflow 2.8 | 5 DAGs for data + ML lifecycle |
| Containerisation | Docker + Kubernetes | Service deployment + HPA |
| CI/CD | GitHub Actions | Lint → test → build → deploy |
| Monitoring | Prometheus + Grafana | Latency, CTR, errors, infra |

---

## A/B Testing Design

Users are assigned deterministically to experiment variants using:

```
bucket = MD5(user_id + experiment_name) % 100
```

This ensures:
- Same user always sees same variant (no flicker)
- No server-side state needed for assignment
- Uniformly distributed across buckets

**Active experiment: `ranking_model`**

| Variant | Traffic | Algorithm |
|---------|---------|-----------|
| `matrix_factorization` | 33% | MF collaborative filter → LGB ranker |
| `two_tower` | 34% | Two-Tower ANN → LGB ranker |
| `hybrid` | 33% | Two-Tower + MF merged → Ensemble ranker |

Statistical significance is computed via two-proportion z-test on CTR.

---

## Airflow DAG Schedule

| DAG | Schedule | Description |
|-----|----------|-------------|
| `daily_data_pipeline` | `@daily` 00:00 | Data quality checks + DVC versioning |
| `feature_generation_pipeline` | `@daily` 01:00 | Batch user/item feature computation |
| `embedding_generation_pipeline` | `@daily` 02:00 | Regenerate embeddings + FAISS rebuild |
| `model_training_pipeline` | `@weekly` Mon 03:00 | Full model retraining |
| `model_deployment_pipeline` | Manual / API trigger | Champion/challenger promotion |

---

## Security Notes

- Non-root container users in all Dockerfiles
- Secrets managed via Kubernetes Secrets (never in ConfigMap)
- Redis password support via `REDIS_PASSWORD` env var
- HTTPS termination at NGINX Ingress level
- Input validation via Pydantic models on all API endpoints
