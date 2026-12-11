# 智链 Agent 平台

智链 Agent 平台是基于课程项目扩展的 Agent 管理与运行平台，提供版本化 Agent、检索增强对话、受约束的工具调用和流式运行观测。

[![CI](https://github.com/yushengio/zhilian-agent-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/yushengio/zhilian-agent-platform/actions/workflows/ci.yml)
[![E2E](https://github.com/yushengio/zhilian-agent-platform/actions/workflows/e2e.yml/badge.svg)](https://github.com/yushengio/zhilian-agent-platform/actions/workflows/e2e.yml)

## 能力

- Agent 版本发布与回滚；提示词变量按版本冻结，并在会话中沿用。
- SSE 流式对话支持多轮工具调用、取消与断开清理。
- 10 个内置工具及 HTTP API、预设 SQL 模板查询接入，统一执行校验、超时、日志和结果截断。
- 知识库文档处理、Milvus 向量检索与 BM25 混合排序（RRF）。
- 模型供应商和用量费用管理，以及 RBAC、审计、API Key 与登录防爆破。

工具接入类型为 `builtin`、`http_api`、`db_query`。内置工具为 `get_current_time`、`calculator`、`knowledge_search`、`web_fetch`、`json_extract`、`date_calc`、`unit_convert`、`regex_extract`、`text_stats`、`encode_decode`。

## 架构

```mermaid
flowchart LR
  UI[React 19 + TypeScript] -->|REST / SSE| API[FastAPI]
  API --> Agent[Agent runtime]
  Agent --> Vars[变量解析与版本快照]
  Agent --> RAG[Milvus + BM25 / RRF]
  Agent --> Exec[统一工具执行器]
  Exec --> Builtins[10 个内置工具]
  Exec --> HTTP[HTTP API 工具]
  Exec --> SQL[db_query 预设模板]
  SQL --> DS[加密数据源]
  Agent --> LLM[OpenAI 兼容模型客户端]
  API --> MySQL[(MySQL)]
  API --> Redis[(Redis 限流与并发租约)]
  API --> MinIO[(MinIO 文件存储)]
  RAG --> Embed[向量化客户端]
  Load[本地压测脚本与 Mock LLM] -. 隔离验收 .-> API
```

## 核心设计

- **运行时与断开清理**：多轮工具循环、SSE 事件与对话持久化见 [`runtime.py`](src/modules/agent/runtime.py)；并发租约与取消清理见 [`chat_limits.py`](src/infra/chat_limits.py)。
- **变量与版本**：请求值校验、默认值和单遍模板渲染见 [`variables.py`](src/modules/agent/variables.py)；发布快照与回滚见 [`version_snapshot.py`](src/modules/agent/version_snapshot.py)。
- **统一工具执行**：JSON Schema、权限、超时、日志和响应截断见 [`executor.py`](src/modules/tool/executor.py)；注册表见 [`registry.py`](src/modules/tool/builtins/registry.py)。
- **HTTP 与数据库安全**：HTTP 出口规则见 [`TOOL_HTTP_SECURITY.md`](docs/TOOL_HTTP_SECURITY.md)；SQL AST 校验、参数绑定及只读执行见 [`db_query.py`](src/modules/tool/db_query.py) 和 [`TOOL_DB_SECURITY.md`](docs/TOOL_DB_SECURITY.md)。
- **混合检索**：向量与全文结果通过 RRF 合并，见 [`milvus_client.py`](src/infra/milvus_client.py) 与 [`knowledge` 模块](src/modules/knowledge/)。
- **限流与并发**：聊天速率限制和并发租约见 [`chat_limits.py`](src/infra/chat_limits.py)；API Key 请求限流见 [`api_key` 模块](src/modules/api_key/)。

## 性能与搭建实测

压测为 Windows 本机单实例、MySQL/Redis 本地容器和 Mock LLM（首 token 800 ms）的有限时长测试，不代表真实模型、生产硬件或长期容量。判定门槛为成功率至少 99%，且首内容 P95 不超过 1800 ms。

| 场景 | 配置 | 成功 | 首内容 P95 | 结论 |
|---|---|---:|---:|---|
| 纯对话 S1 | 1 worker，50 并发 | 200/200（100%） | 1268.5 ms | 达标 |
| 纯对话 S1 | 2 workers，100 并发 | 400/400（100%） | 1139.7 ms | 达标 |
| 纯对话 S1 | 4 workers，200 并发 | 682/682（100%） | 1214.3 ms | 达标 |
| 一轮工具 S2 | 1 worker，10 并发 | 33/33（100%） | 1769.1 ms | 达标 |

以上是各已测配置中报告记录的达标点，不据此推断未测并发。四 worker 工具场景未达到 1800 ms 判定门槛；RAG 并发和真实模型未测。完整阶段结果、失败统计与复现命令见[压测报告](docs/benchmarks/2026-12-压测报告.md)。搭建对照记录 E1/E2 平台配置 7/9 个页面步骤、11/15 个字段、0 行新增代码；手写基线 268/299 行。人工耗时由使用者填写，未计算效率提升比例，详见[搭建效率对比](docs/benchmarks/搭建效率对比.md)。

![压测达标点](docs/images/09-loadtest-results.png)

## 快速开始

需要 Docker Compose v2。以下命令使用专属 `cg-portfolio-*` 容器和独立数据卷，只在 `127.0.0.1:8089` 暴露控制台；MySQL 库固定为 `zhilian_test`、Redis 为 DB 15，聊天和向量化启用假模型，不需要真实供应商 Key。

Windows PowerShell（在项目根目录运行）：

```powershell
docker compose --env-file NUL -f docker/docker-compose.demo.yaml up -d --build --wait --wait-timeout 300
docker compose --env-file NUL -f docker/docker-compose.demo.yaml exec -T cg-backend python -m scripts.seed_e2e
```

Linux/macOS 将 `--env-file NUL` 改为 `--env-file /dev/null`。空环境文件阻止 Compose 自动加载根目录 `.env`，容器设置 `SETTINGS_ENV_FILE=none`。所有演示凭据均固定在[演示 Compose](docker/docker-compose.demo.yaml)，只适合本机演示。

打开 `http://localhost:8089`，演示账号为 `admin`，演示密码为 `Demo-Only-Password-123!`。初始化脚本会删除并重建**演示实例自己的** `zhilian_test`，重复执行会重置演示数据。停止演示：

```powershell
docker compose --env-file NUL -f docker/docker-compose.demo.yaml down
```

`down` 保留演示数据卷。真实开发环境使用 [开发 Compose](docker/docker-compose.yaml)，生产部署使用 [生产 Compose](docker/docker-compose.prod.yaml) 并配置自己的凭据；生产模式禁止假模型。开发依赖安装：`python -m pip install -r requirements-dev.txt`，前端在 `app/` 执行 `npm ci`。本仓库的自动化验收不操作开发库 `zhilian`。

## 截图

主流程截图由 `cd app; npm run e2e` 使用隔离测试库和假模型生成；提示词变量、数据库工具和数据源页面由 API 模拟 E2E 生成。压测图只绘制报告中的实测值。

| 工作台 | 流式对话 |
|---|---|
| ![工作台](docs/images/01-workbench.png) | ![流式对话](docs/images/02-agent-chat.png) |

| 知识库检索 | 对话详情 |
|---|---|
| ![知识库检索](docs/images/03-knowledge-retrieval.png) | ![对话详情](docs/images/04-conversation-detail.png) |

| 费用统计 | Agent 会话变量 |
|---|---|
| ![费用统计](docs/images/05-cost-statistics.png) | ![Agent 会话变量](docs/images/06-prompt-variables.png) |

| db_query 配置 | 数据源管理 |
|---|---|
| ![db_query 配置](docs/images/07-db-query-tool.png) | ![数据源管理](docs/images/08-tool-datasources.png) |

## 项目来源与本人工作

项目基于课程项目[原课程 Agent 平台](https://gitee.com/leifengyang/chenguang-agent-platform)扩展，原项目 Apache-2.0 许可证保留在 [`LICENSE`](LICENSE)。本仓库在版权与许可文件之外增加了修改说明和扩展内容；重新分发时应继续保留许可证、版权与归属声明，并标注修改过的文件，具体以 [Apache-2.0 第 4 条](https://www.apache.org/licenses/LICENSE-2.0#section-4)为准。

课程项目提供的基础以其上游仓库和原始许可证为准；本仓库提交历史可核对的扩展包括 RAG 与 Agent 运行时、模型与费用观测、权限审计和安全控制、HTTP/数据库工具、提示词变量、并发测试、Docker 与 CI。当前连续任务的提交为 `8529072`（变量）、`418e624`（工具）、`6b251b9`（压测）；每个任务的文件清单和验收见 [`docs/tasks/`](docs/tasks/README.md) 与 [`docs/tasks/delivery/`](docs/tasks/PROGRESS.md)。

| 来源边界 | 本仓库可核对的范围 |
|---|---|
| 课程学习基线（本地历史 `83292c8` 及以前） | 基础管理页面与 CRUD、登录和 RBAC 雏形、知识库文件上传；不将这些作为本仓库新增设计。 |
| 本仓库扩展（任务 01–10） | 认证加固、配置一致性、模型接入与费用、RAG、Agent 运行时、审计和部署；逐项验收链接保留在任务记录。 |
| 本轮扩展（任务 11–14） | 版本化变量、统一工具与 MySQL 数据源、可复现压测、作品集说明和隔离演示。 |

本地学习基线是本仓库历史中的划分点，不宣称它与当前上游仓库逐文件相同；上游版权和课程来源继续保留。

最近三项提交的 `git show --shortstat` 记录为 38、51、47 个修改文件；压测提交包含原始请求与资源样本，不将数据行数当作业务代码产出。详见[逐项交付](docs/tasks/delivery/14.md)。

## 开发过程记录

[`docs/tasks/`](docs/tasks/README.md) 保存任务契约和逐项验收，[`docs/reviews/`](docs/reviews/2026-11-30-项目续审.md) 保存代码续审与差距核查，[`AGENTS.md`](AGENTS.md) 保存仓库协作与环境约束。这些记录包含开发过程和本机环境背景；是否从公开仓库移除由仓库所有者决定。

## 验收

本机测试入口强制不读取 `.env`：请使用 `python -m scripts.testing.run -q`，或通过环境变量提供 `DB_PASSWORD` 和 `REDIS_PASSWORD` 后运行 `python -m pytest -q`；测试仅使用 `zhilian_test` 和 Redis 15 号库。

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

自动化测试默认排除 `live` 测试，使用 Mock 模型或合成 API，不需要真实供应商 Key。E2E 初始化只操作 `zhilian_test` 和 Redis DB 15。受本仓库协作规则约束的验收使用 `python -m scripts.testing.run -q`，显式禁用 dotenv。基于独立 Docker 演示重生成主流程截图的方法见[任务14交付](docs/tasks/delivery/14.md)。

## 已知限制

- 后台作业由应用进程触发并由 Redis 锁协调，不是持久化任务队列。
- 未实现邮件或企业微信告警投递；未提供 Kubernetes、高可用或 TLS 证书配置。
- 真实模型质量、外部供应商延迟、RAG 高并发和生产部署容量未由本仓库的自动化验收证明。
