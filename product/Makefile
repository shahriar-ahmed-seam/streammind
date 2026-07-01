# ─────────────────────────────────────────────────
# StreamMind Ultra – Makefile
# ─────────────────────────────────────────────────

.PHONY: help install test lint format clean docker-up docker-down train-all build-index

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-30s\033[0m %s\n", $$1, $$2}'

install:  ## Install Python dependencies
	pip install -r requirements.txt
	pip install -e .

install-dev:  ## Install dev dependencies
	pip install -r requirements.txt
	pip install -e ".[dev]"
	pre-commit install

test:  ## Run test suite
	pytest tests/ -v --cov=src --cov-report=html --cov-report=term

test-unit:  ## Run unit tests only
	pytest tests/ -v -m "not integration" --cov=src

test-integration:  ## Run integration tests
	pytest tests/ -v -m integration

lint:  ## Lint code
	ruff check src/ services/ streaming/ pipelines/
	mypy src/ --ignore-missing-imports

format:  ## Format code
	black src/ services/ streaming/ pipelines/ tests/
	ruff check --fix src/ services/

clean:  ## Clean build artifacts
	find . -type f -name "*.pyc" -delete
	find . -type d -name "__pycache__" -delete
	find . -type d -name "*.egg-info" -exec rm -rf {} +
	rm -rf build/ dist/ .pytest_cache/ htmlcov/ .coverage

# ── Data ───────────────────────────────────────────────────────────

download-data:  ## Download MovieLens dataset
	python data/scripts/download_data.py

preprocess-data:  ## Preprocess raw data
	python data/scripts/preprocess_data.py

generate-events:  ## Generate simulated user events
	python data/scripts/generate_events.py --num-events 100000

# ── Training ───────────────────────────────────────────────────────

train-mf:  ## Train Matrix Factorization model
	python src/training/train_matrix_factorization.py

train-two-tower:  ## Train Two-Tower neural network
	python src/training/train_two_tower.py

train-ranking:  ## Train ranking model
	python src/training/train_ranking.py

train-all: train-mf train-two-tower train-ranking  ## Train all models

build-index:  ## Build FAISS vector index
	python src/vector_search/faiss_index.py --build

# ── Services ───────────────────────────────────────────────────────

run-api:  ## Start recommendation API
	uvicorn services.recommendation_service.main:app --reload --port 8000

run-event-service:  ## Start event ingestion service
	uvicorn services.event_service.main:app --reload --port 8001

run-feature-service:  ## Start feature serving service
	uvicorn services.feature_service.main:app --reload --port 8002

run-consumer:  ## Start Kafka consumer
	python streaming/kafka_consumers/event_consumer.py

# ── Docker ─────────────────────────────────────────────────────────

docker-up:  ## Start all Docker services
	docker-compose up -d

docker-down:  ## Stop all Docker services
	docker-compose down

docker-build:  ## Build Docker images
	docker-compose build

docker-logs:  ## Follow Docker logs
	docker-compose logs -f

docker-clean:  ## Remove all containers and volumes
	docker-compose down -v --remove-orphans

# ── Frontend ───────────────────────────────────────────────────────

frontend-install:  ## Install frontend dependencies
	cd frontend && npm install

frontend-dev:  ## Start frontend development server
	cd frontend && npm start

frontend-build:  ## Build frontend for production
	cd frontend && npm run build

# ── MLflow ─────────────────────────────────────────────────────────

mlflow-ui:  ## Start MLflow UI
	mlflow ui --host 0.0.0.0 --port 5000

# ── DVC ────────────────────────────────────────────────────────────

dvc-init:  ## Initialize DVC
	dvc init

dvc-pull:  ## Pull data from DVC remote
	dvc pull

dvc-push:  ## Push data to DVC remote
	dvc push

# ── Full Stack ─────────────────────────────────────────────────────

setup-full: install download-data preprocess-data train-all build-index  ## Full setup pipeline

demo: docker-up generate-events  ## Start demo environment
	@echo "Services starting... visit http://localhost:3000"
