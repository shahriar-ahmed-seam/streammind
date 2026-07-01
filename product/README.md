# StreamMind Ultra – Real-Time AI Recommendation Platform

[![CI/CD](https://github.com/your-org/streammind-ultra/actions/workflows/ci.yml/badge.svg)](https://github.com/your-org/streammind-ultra/actions)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)
[![MLflow](https://img.shields.io/badge/MLflow-tracked-brightgreen)](https://mlflow.org/)
[![Docker](https://img.shields.io/badge/Docker-ready-blue)](https://www.docker.com/)

> A production-grade, large-scale recommendation system inspired by Netflix and YouTube architectures — featuring two-stage retrieval, real-time feature pipelines, vector similarity search, and full MLOps instrumentation.

---

## Table of Contents

- [System Architecture](#system-architecture)
- [Tech Stack](#tech-stack)
- [Key Features](#key-features)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [ML Architecture](#ml-architecture)
- [Data Pipeline](#data-pipeline)
- [Feature Store](#feature-store)
- [Streaming Pipeline](#streaming-pipeline)
- [API Reference](#api-reference)
- [Frontend Dashboard](#frontend-dashboard)
- [Monitoring](#monitoring)
- [A/B Testing](#ab-testing)
- [MLOps Pipelines](#mlops-pipelines)
- [Deployment](#deployment)
- [Contributing](#contributing)

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        USER INTERACTION LAYER                        │
│                    React Dashboard / REST API                        │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ Events (watch, click, rate, search)
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                        EVENT STREAMING                               │
│                     Apache Kafka Cluster                             │
│           (user-events topic / feature-updates topic)               │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                   REAL-TIME FEATURE PROCESSING                       │
│              Kafka Consumer → Feature Update Service                 │
└──────────┬───────────────────────────────────────────┬──────────────┘
           │                                           │
           ▼                                           ▼
┌──────────────────────┐              ┌───────────────────────────────┐
│  ONLINE FEATURE STORE│              │   OFFLINE FEATURE STORE        │
│       (Redis)        │              │  (Feast + PostgreSQL/Parquet)  │
│  • user embeddings   │              │  • historical interactions      │
│  • session features  │              │  • batch computed features      │
│  • recent activity   │              │  • training datasets            │
└──────────┬───────────┘              └───────────────┬───────────────┘
           │                                           │
           └──────────────────┬────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    CANDIDATE GENERATION (Stage 1)                    │
│   Two-Tower Neural Network + Matrix Factorization                    │
│   FAISS ANN Search → Top-500 Candidate Items                        │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                       RANKING MODEL (Stage 2)                        │
│    LightGBM Ranker + Deep Neural Ranker                              │
│    Features: similarity score, popularity, recency, genre affinity  │
│    Output: P(click | user, item) → Ranked Top-20                    │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      RECOMMENDATION API                              │
│                    FastAPI + Redis Cache                              │
│         POST /recommend  |  GET /user/{id}/recommendations          │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| **ML Models** | PyTorch, LightGBM, Scikit-learn |
| **Data Processing** | Pandas, PySpark |
| **Streaming** | Apache Kafka |
| **Feature Store** | Feast |
| **Vector Search** | FAISS |
| **Experiment Tracking** | MLflow |
| **Data Versioning** | DVC |
| **Orchestration** | Apache Airflow |
| **Backend** | FastAPI |
| **Frontend** | React + TypeScript + TailwindCSS |
| **Database** | PostgreSQL |
| **Cache** | Redis |
| **Monitoring** | Prometheus + Grafana |
| **Containerization** | Docker + Docker Compose |
| **Orchestration** | Kubernetes |
| **CI/CD** | GitHub Actions |
| **Testing** | PyTest |

---

## Key Features

- **Two-Stage Recommender**: Candidate generation (Two-Tower + MF) + ranking (LightGBM / DNN)
- **Real-Time Personalization**: Kafka event streaming updates features in milliseconds
- **User & Item Embeddings**: Dense vector representations stored in FAISS
- **ANN Search**: Sub-millisecond approximate nearest neighbor lookup
- **Online/Offline Feature Store**: Feast manages low-latency serving and batch training data
- **A/B Testing Engine**: Experiment framework to compare model variants with CTR tracking
- **Full MLOps**: MLflow experiment tracking, DVC data versioning, Airflow orchestration
- **Production Monitoring**: Prometheus metrics, Grafana dashboards, model/feature drift detection
- **Microservices Architecture**: Independent services for recommendations, events, features, training
- **React Admin Dashboard**: Real-time CTR charts, system health, model performance visualization

---

## Project Structure

```
streammind-ultra/
├── data/
│   ├── datasets/                # Raw and processed datasets
│   └── scripts/
│       ├── download_data.py     # MovieLens dataset download
│       ├── preprocess_data.py   # Data cleaning & transformation
│       └── generate_events.py   # Simulated user event generation
│
├── notebooks/
│   ├── 01_data_exploration.ipynb
│   ├── 02_model_prototyping.ipynb
│   └── 03_embedding_analysis.ipynb
│
├── src/
│   ├── models/
│   │   ├── two_tower.py         # Two-Tower neural network
│   │   ├── matrix_factorization.py
│   │   ├── ranking_model.py     # LightGBM + DNN ranker
│   │   └── embeddings.py        # Embedding generation utils
│   ├── features/
│   │   ├── feature_engineering.py
│   │   ├── feast_config.py      # Feast feature store definitions
│   │   └── feature_store.py     # Feature store client
│   ├── training/
│   │   ├── train_two_tower.py
│   │   ├── train_matrix_factorization.py
│   │   └── train_ranking.py
│   ├── vector_search/
│   │   ├── faiss_index.py       # FAISS index management
│   │   └── embedding_service.py
│   └── experimentation/
│       └── ab_testing.py        # A/B testing engine
│
├── services/
│   ├── recommendation_service/
│   │   ├── main.py              # FastAPI app
│   │   ├── recommender.py       # Core recommendation logic
│   │   └── schemas.py           # Pydantic models
│   ├── event_service/
│   │   └── main.py              # Event ingestion API
│   └── feature_service/
│       └── main.py              # Feature serving API
│
├── streaming/
│   ├── kafka_producers/
│   │   └── event_producer.py
│   └── kafka_consumers/
│       ├── event_consumer.py
│       └── feature_updater.py
│
├── pipelines/
│   └── airflow/
│       └── dags/
│           ├── daily_data_pipeline.py
│           ├── feature_generation_pipeline.py
│           ├── model_training_pipeline.py
│           ├── embedding_generation_pipeline.py
│           └── model_deployment_pipeline.py
│
├── frontend/
│   ├── src/
│   │   ├── App.tsx
│   │   ├── components/
│   │   │   ├── RecommendationGrid.tsx
│   │   │   ├── MovieCard.tsx
│   │   │   ├── AdminDashboard.tsx
│   │   │   └── MetricsChart.tsx
│   │   └── services/
│   │       └── api.ts
│   ├── package.json
│   └── tailwind.config.js
│
├── mlops/
│   ├── docker/
│   │   ├── Dockerfile.recommendation
│   │   ├── Dockerfile.training
│   │   └── Dockerfile.frontend
│   ├── kubernetes/
│   │   ├── deployment.yaml
│   │   ├── service.yaml
│   │   └── configmap.yaml
│   └── ci_cd/
│       └── github_actions.yml
│
├── monitoring/
│   ├── prometheus/
│   │   └── prometheus.yml
│   └── grafana/
│       └── dashboards/
│           └── recommendation_dashboard.json
│
├── tests/
│   ├── test_models.py
│   ├── test_api.py
│   ├── test_feature_store.py
│   └── test_vector_search.py
│
├── docs/
│   ├── architecture.md
│   └── system_design.md
│
├── docker-compose.yml
├── requirements.txt
├── setup.py
├── .env.example
├── .gitignore
├── dvc.yaml
└── Makefile
```

---

## Getting Started

### Prerequisites

- Python 3.10+
- Docker & Docker Compose
- Node.js 18+
- Git

### Quick Start (Docker)

```bash
# 1. Clone the repository
git clone https://github.com/your-org/streammind-ultra.git
cd streammind-ultra

# 2. Copy environment variables
cp .env.example .env

# 3. Start all services
docker-compose up -d

# 4. Download and prepare data
docker-compose exec training python data/scripts/download_data.py
docker-compose exec training python data/scripts/preprocess_data.py

# 5. Train initial models
docker-compose exec training python src/training/train_matrix_factorization.py
docker-compose exec training python src/training/train_two_tower.py
docker-compose exec training python src/training/train_ranking.py

# 6. Build embeddings and FAISS index
docker-compose exec training python src/vector_search/faiss_index.py --build

# 7. Start event simulation
docker-compose exec event-service python data/scripts/generate_events.py

# 8. Access services
# API:         http://localhost:8000/docs
# Frontend:    http://localhost:3000
# MLflow:      http://localhost:5000
# Airflow:     http://localhost:8080
# Grafana:     http://localhost:3001
# Prometheus:  http://localhost:9090
```

### Local Development Setup

```bash
# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Install package in development mode
pip install -e .

# Start infrastructure (Kafka, Redis, PostgreSQL)
docker-compose up -d kafka redis postgres zookeeper

# Start the recommendation service
uvicorn services.recommendation_service.main:app --reload --port 8000

# Start the event service
uvicorn services.event_service.main:app --reload --port 8001
```

---

## ML Architecture

### Stage 1 – Candidate Generation

```
User Query
    │
    ▼
[User Embedding Tower]    [Item Embedding Tower]
    │                           │
FC(512) → ReLU              FC(512) → ReLU
    │                           │
FC(256) → ReLU              FC(256) → ReLU
    │                           │
FC(128) → L2 Norm           FC(128) → L2 Norm
    │                           │
    └────────── Dot Product ────┘
                    │
              Cosine Similarity
                    │
            FAISS ANN Search
                    │
            Top-500 Candidates
```

### Stage 2 – Ranking Model

```
Top-500 Candidates
       │
       ▼
Feature Engineering:
  - user_item_similarity (from Stage 1)
  - user_genre_embedding dot item_genre
  - item_global_popularity
  - item_recency_score
  - user_watch_count_last_7d
  - user_avg_rating
  - session_context_features
       │
       ▼
LightGBM Ranker (LambdaRank objective)
  OR
Deep Neural Ranker (multi-layer MLP with batch norm)
       │
       ▼
P(click | user, item) scores
       │
       ▼
Ranked Top-20 Recommendations
```

---

## Feature Store

Feast-managed features with dual-store architecture:

| Feature | Source | Store |
|---|---|---|
| `user_watch_count_7d` | Kafka events | Online (Redis) |
| `user_genre_embedding` | Batch training | Both |
| `user_avg_rating` | PostgreSQL | Offline |
| `movie_popularity_score` | Daily batch | Both |
| `movie_click_rate_24h` | Kafka events | Online (Redis) |
| `user_last_active` | Events | Online (Redis) |

---

## API Reference

### Recommendation Service

```
POST /recommend
  Body: { "user_id": "u123", "context": {...}, "limit": 20 }
  Returns: List of ranked movie recommendations

GET /user/{user_id}/recommendations
  Returns: Cached personalized recommendations

GET /trending
  Returns: Top trending movies (global)

POST /events
  Body: { "user_id": "u123", "event_type": "watch_movie", "item_id": "m456" }
  Returns: Event acknowledgment

GET /metrics
  Returns: Prometheus-format system metrics

GET /ab-test/assignment/{user_id}
  Returns: Current model variant assignment for user
```

---

## Monitoring

Prometheus metrics exposed at `/metrics`:

- `recommendation_latency_seconds` – P50/P95/P99 recommendation latency
- `candidate_generation_latency_seconds` – Stage 1 latency
- `ranking_latency_seconds` – Stage 2 latency
- `recommendations_served_total` – Counter of recommendations served
- `events_processed_total` – Kafka events processed
- `feature_store_hits_total` / `feature_store_misses_total` – Cache performance
- `model_prediction_score` – Score distribution histogram
- `ctr_rate` – Click-through rate gauge

Grafana dashboards available at `monitoring/grafana/dashboards/`.

---

## A/B Testing

The experimentation platform supports concurrent model experiments:

```python
from src.experimentation.ab_testing import ABTestingEngine

engine = ABTestingEngine()

# Register experiment
engine.register_experiment(
    name="ranking_model_v2",
    variants=["control", "treatment"],
    traffic_split=[0.5, 0.5]
)

# Get variant for user
variant = engine.get_variant(user_id="u123", experiment="ranking_model_v2")
```

---

## MLOps Pipelines

Airflow DAGs running on schedule:

| DAG | Schedule | Purpose |
|---|---|---|
| `daily_data_pipeline` | `@daily` | Download, clean, version data |
| `feature_generation_pipeline` | `@daily` | Compute batch features, update offline store |
| `model_training_pipeline` | `@weekly` | Full model retraining with MLflow tracking |
| `embedding_generation_pipeline` | `@daily` | Regenerate user/item embeddings, rebuild FAISS |
| `model_evaluation_pipeline` | `@weekly` | Offline evaluation, metric comparison |
| `model_deployment_pipeline` | On-demand | Champion/challenger deployment with rollback |

---

## License

MIT License — see [LICENSE](LICENSE) for details.

---

*Built to demonstrate production-grade MLOps and large-scale recommendation system design.*
