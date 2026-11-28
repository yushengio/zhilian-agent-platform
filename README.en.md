# Chenguang Agent Platform

Chenguang Agent Platform is an open-source workspace for managing language models, knowledge bases, tools, and production-ready AI agents.

## Features

- Agent configuration, publishing, rollback, retrieval-augmented generation, tools, and streaming conversations.
- Model-provider management, connectivity tests, token usage and cost analytics.
- Document ingestion, chunking, vector search, BM25, and reciprocal-rank fusion.
- Conversation history and feedback, audit logs, API keys, alert rules, and allowlisted system settings.
- User and role management, login throttling, JWT revocation, and cached permission checks.
- Docker Compose deployment, GitHub Actions CI, browser tests, and a responsive React console.

## Architecture

```mermaid
flowchart LR
  UI[React + TypeScript] -->|REST / SSE| API[FastAPI]
  API --> Auth[Auth and RBAC]
  API --> Agent[Agent Runtime]
  Agent --> RAG[Milvus Dense + BM25 / RRF]
  Agent --> Tools[Built-in and HTTP Tools]
  Agent --> LLM[LLM Client]
  API --> DB[(MySQL)]
  API --> Cache[(Redis)]
  API --> Files[(MinIO)]
  LLM --> Provider[DeepSeek and compatible providers]
```

The backend follows `api → service → repository → model/schema`. SSE provides one-way incremental output. Each knowledge base has its own Milvus collection; dense and sparse rankings are combined with RRF. Usage is recorded in independent transactions, and API keys are stored as SHA-256 hashes. HTTP tools block private-network destinations. Background work is scheduled in-process and coordinated by Redis locks; it does not provide durable queue retries.

## Quick start

Install Python 3.12, Node 24, and Docker Compose v2. Run `scripts/init.ps1` on Windows or `scripts/init.sh` on Linux/macOS. On first run, the script copies `.env.example` to `.env`; fill in database credentials, model keys, and the administrator password, then run it again. The console is served at `http://localhost:8088`.

For local development, install `requirements-dev.txt`, start the development middleware with `docker compose -f docker/docker-compose.yaml --project-directory . up -d`, run `python -m alembic upgrade head` and `python -m scripts.seed_admin`, then start the backend with `python -m uvicorn src.main:app --reload --port 8080`. In `app/`, run `npm ci` and `npm run dev`. The frontend requires the real backend; Mock services have been removed.

## Checks

```bash
python -m pytest -q
python -m ruff check .
cd app && npx tsc -b && npm run lint && npm test && npm run build
npm run e2e # run from app/; uses chenguang_e2e, Redis DB 15, and deterministic fake models
```

Real provider tests are explicitly marked `live` and are excluded by default. `LLM_FAKE_MODE=true` is for isolated tests only and is rejected in production.

## Screenshots

`npm run e2e` regenerates the five screenshots under `docs/images/` using the Playwright flow and fake model mode.

## Limitations

The project does not include email or enterprise-chat alert delivery, Kubernetes, or TLS certificate management. Scheduled work relies on app workers and Redis locks rather than a durable queue.

## Acknowledgements

Based on the course project [Chenguang Agent Platform](https://gitee.com/leifengyang/chenguang-agent-platform), extended with RAG, agent runtime, model usage analytics, audit and API key management, security controls, deployment, and CI. The original LICENSE is retained.

GitHub Actions workflows are included, but this repository's remote is the Gitee course upstream. To publish on GitHub, create a GitHub repository and configure/push the remote yourself; this workspace does not push changes.
