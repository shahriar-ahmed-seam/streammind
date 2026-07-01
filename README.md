<div align="center">

# 📡 StreamMind Ultra

### Real-time AI recommendations at Netflix scale

A production-grade recommendation platform: **two-stage retrieval**, **real-time Kafka feature pipelines**, **FAISS vector search**, and **full MLOps** — serving personalized picks in milliseconds.

[![Next.js](https://img.shields.io/badge/Next.js-14-black?logo=next.js)](https://nextjs.org)
[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)](https://docker.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-f43f5e.svg)](LICENSE)

**[🌐 Live Site](https://streammind.vercel.app)** · **[📦 Platform Source](./product)**

</div>

---

## Overview

This repository pairs a **cinematic Next.js product website** with the full **StreamMind Ultra platform source** in [`/product`](./product) — a large-scale recommender inspired by Netflix and YouTube architectures.

## ✨ Website highlights

- Cinematic 4K hero with ambient glow and film-grain overlay
- Scroll-choreographed reveals (Framer Motion)
- Live serving-dashboard mockup with CTR and latency cards
- Fully responsive, SEO-ready, zero runtime secrets

## 🧠 The platform (in `/product`)

| Capability | Detail |
|---|---|
| **Two-stage recommender** | Two-Tower + Matrix Factorization retrieval → LightGBM / DNN ranking |
| **Real-time pipeline** | Apache Kafka event streaming into online features (Redis) |
| **Vector search** | FAISS ANN over user/item embeddings, sub-millisecond lookup |
| **Feature store** | Feast dual online/offline architecture |
| **A/B testing** | Champion/challenger experiments with live CTR tracking |
| **MLOps** | MLflow, DVC, and Airflow DAGs for training & deployment |
| **Monitoring** | Prometheus + Grafana with drift detection |

## 🚀 Run the website locally

```bash
npm install
npm run dev        # → http://localhost:3000
npm run build      # production build
```

## 🐳 Run the platform

```bash
cd product
cp .env.example .env
docker-compose up -d
# API http://localhost:8000/docs · MLflow :5000 · Grafana :3001
```

Full platform docs live in [`product/README.md`](./product/README.md) and [`product/DOCUMENTATION.md`](./product/DOCUMENTATION.md).

## ☁️ Deployment

- **Website** → Vercel (this repo root, zero config).
- **Platform** → Docker Compose locally, or Render / Kubernetes for the API, workers, and infra (Kafka, Redis, PostgreSQL).

## 🧱 Website stack

Next.js 14 · Tailwind CSS 3 · Framer Motion · Lucide · Vercel.

## 📜 License

[MIT](LICENSE) © Shahriar Ahmed. Imagery via [Unsplash](https://unsplash.com).
