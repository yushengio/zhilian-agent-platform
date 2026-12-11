# Zhilian Agent Platform

Zhilian Agent Platform extends a course project with versioned agents, retrieval-augmented conversations, constrained tool execution, and streaming observability.

[![CI](https://github.com/yushengio/zhilian-agent-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/yushengio/zhilian-agent-platform/actions/workflows/ci.yml)
[![E2E](https://github.com/yushengio/zhilian-agent-platform/actions/workflows/e2e.yml/badge.svg)](https://github.com/yushengio/zhilian-agent-platform/actions/workflows/e2e.yml)

## Capabilities

- Publish and roll back agent versions; prompt variables are frozen per version and retained across a conversation.
- Stream SSE responses with multi-round tool calls, cancellation, and disconnect cleanup.
- Execute 10 built-in tools plus HTTP API and parameterized, pre-approved SQL templates through a shared validation and timeout path.
- Ingest knowledge-base documents and combine Milvus vector retrieval with BM25 using reciprocal-rank fusion (RRF).
- Manage model providers and usage alongside RBAC, audit events, API keys, and login throttling.

## Architecture

```mermaid
flowchart LR
  UI[React 19 + TypeScript] -->|REST / SSE| API[FastAPI]
  API --> Agent[Agent runtime]
  Agent --> Vars[Variables and version snapshots]
  Agent --> RAG[Milvus + BM25 / RRF]
  Agent --> Exec[Shared tool executor]
  Exec --> Builtins[10 built-in tools]
  Exec --> HTTP[HTTP API tools]
  Exec --> SQL[Pre-approved db_query templates]
  SQL --> DS[Encrypted data sources]
  Agent --> LLM[OpenAI-compatible model client]
  API --> MySQL[(MySQL)]
  API --> Redis[(Rate limits and concurrency leases)]
  API --> MinIO[(File storage)]
  Load[Local load tests and Mock LLM] -. isolated checks .-> API
```

## Core design

- Runtime loop and disconnect cleanup: [`runtime.py`](src/modules/agent/runtime.py), [`chat_limits.py`](src/infra/chat_limits.py).
- Variable validation and single-pass rendering: [`variables.py`](src/modules/agent/variables.py); version snapshots and rollback: [`version_snapshot.py`](src/modules/agent/version_snapshot.py).
- Shared tool validation, timeout, logging, and truncation: [`executor.py`](src/modules/tool/executor.py); built-in registry: [`registry.py`](src/modules/tool/builtins/registry.py).
- HTTP and database boundaries: [`TOOL_HTTP_SECURITY.md`](docs/TOOL_HTTP_SECURITY.md), [`db_query.py`](src/modules/tool/db_query.py), [`TOOL_DB_SECURITY.md`](docs/TOOL_DB_SECURITY.md).
- Hybrid retrieval: [`milvus_client.py`](src/infra/milvus_client.py) and the [`knowledge` module](src/modules/knowledge/).
- Rate limits and leases: [`chat_limits.py`](src/infra/chat_limits.py) and the [`api_key` module](src/modules/api_key/).

## Measured performance

Finite-duration measurements on one Windows host with local MySQL/Redis and a Mock LLM (800 ms first-token delay). The pass threshold was at least 99% success and first-content P95 no higher than 1,800 ms. These results do not establish production capacity or real-provider performance.

| Scenario | Configuration | Successful | First-content P95 | Result |
|---|---|---:|---:|---|
| Text only | 1 worker, 50 concurrent | 200/200 (100%) | 1,268.5 ms | Pass |
| Text only | 2 workers, 100 concurrent | 400/400 (100%) | 1,139.7 ms | Pass |
| Text only | 4 workers, 200 concurrent | 682/682 (100%) | 1,214.3 ms | Pass |
| One tool call | 1 worker, 10 concurrent | 33/33 (100%) | 1,769.1 ms | Pass |

The four-worker tool scenario did not meet the threshold. RAG concurrency and real models were not measured. See the [load-test report](docs/benchmarks/2026-12-压测报告.md). The build comparison measured 7/9 platform page steps, 11/15 fields, and zero added code lines versus 268/299 lines in a small hand-written baseline; manual time remains for the user to fill in, so no time-saving percentage is claimed ([comparison](docs/benchmarks/搭建效率对比.md)).

![Measured load-test points](docs/images/09-loadtest-results.png)

## Quick start

The dedicated Docker Compose demo uses `zhilian_test`, Redis database 15, and `LLM_FAKE_MODE=true`; it requires no real model or embedding API keys. Dedicated cg-portfolio containers and volumes keep the demo separate; the seed script recreates its test database. The console is available on localhost:8089. See the [PowerShell commands in the Chinese README](README.md#快速开始).

Production deployment uses [`docker-compose.prod.yaml`](docker/docker-compose.prod.yaml), requires separately configured credentials, and rejects fake-model mode.

## Screenshots

The main-flow screenshots use the isolated fake-model E2E flow; prompt variables and database-tool pages use synthetic API responses.

| Agent conversation | Prompt variables | Database query tool | Data sources |
|---|---|---|---|
| ![Agent conversation](docs/images/02-agent-chat.png) | ![Prompt variables](docs/images/06-prompt-variables.png) | ![Database query](docs/images/07-db-query-tool.png) | ![Data sources](docs/images/08-tool-datasources.png) |

## Project origin and contribution

This repository extends the [original Agent Platform course project](https://gitee.com/leifengyang/chenguang-agent-platform). The original Apache-2.0 `LICENSE` is retained. Redistribution should preserve the license, copyright, and attribution notices and mark modified files as required by [section 4 of Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0#section-4).

Repository extensions include the RAG and agent runtime, model usage accounting, access and audit controls, HTTP/database tools, prompt variables, load testing, deployment, and CI. Recent task commits are `8529072` (prompt variables), `418e624` (tools), and `6b251b9` (load tests). [`docs/tasks/`](docs/tasks/README.md) contains task contracts; [`docs/tasks/delivery/`](docs/tasks/PROGRESS.md) contains progress and acceptance records. [`docs/reviews/`](docs/reviews/2026-11-30-项目续审.md) preserves code-review and gap-analysis records. These files include development-process and environment context; repository owners decide whether to remove them before making a repository public.

The local learning baseline through `83292c8` already contained management pages and CRUD, early authentication/RBAC, and file uploads. These are credited as course-based work rather than new designs. Tasks 01–10 implement the runtime, retrieval, accounting, security, and deployment extensions; tasks 11–14 add versioned variables, database tools, reproducible measurements, and portfolio delivery. This historical boundary does not claim file-for-file equivalence with the present upstream repository.

## Checks

Local tests always disable `.env` loading: run `python -m scripts.testing.run -q`, or provide `DB_PASSWORD` and `REDIS_PASSWORD` as environment variables before `python -m pytest -q`; tests use only `zhilian_test` and Redis database 15.

```powershell
python -m pytest -q
python -m ruff check .
cd app
npx tsc -b
npm run lint
npm test
npm run build
npm run e2e
```

Automated tests exclude `live` checks by default and use mocked models or synthetic APIs. E2E setup is restricted to `zhilian_test` and Redis database 15.

## Limitations

Background jobs rely on app processes and Redis locks rather than a durable queue. Alert delivery, Kubernetes, high availability, and TLS deployment are not included. Real-model quality, production deployment capacity, and high-concurrency RAG remain unverified.
