# 辰光 Agent 平台

辰光 Agent 平台是一个用于管理大模型、知识库、工具和对话流程的开源 Agent 平台，提供从 Agent 配置、发布到运行观测的完整后端与 Web 控制台。

## 功能

- Agent 配置、版本发布、回滚、RAG、工具调用和 SSE 流式对话。
- 多供应商模型管理、模型连通测试、用量与人民币费用统计。
- 知识库上传、文档解析与分块、向量和 BM25 混合检索（RRF）。
- 对话记录、反馈、审计日志、API Key、告警规则和系统配置。
- 用户、角色、权限管理；登录限流、防爆破、JWT 吊销和权限缓存。
- Docker Compose 一键部署；React 管理控制台适配桌面和窄屏。

## 功能截图

这些截图由 `npm run e2e` 在假模型模式和演示数据中生成，位于 `docs/images/`。

| 工作台 | Agent 流式对话 |
|---|---|
| ![工作台](docs/images/01-workbench.png) | ![Agent 对话](docs/images/02-agent-chat.png) |

| 知识库检索 | 对话详情 |
|---|---|
| ![知识库检索](docs/images/03-knowledge-retrieval.png) | ![对话详情](docs/images/04-conversation-detail.png) |

![费用统计](docs/images/05-cost-statistics.png)

## 架构

```mermaid
flowchart LR
  Browser[React 19 + TypeScript] -->|REST / SSE| API[FastAPI]
  API --> Auth[认证与 RBAC]
  API --> Agent[Agent Runtime]
  Agent --> RAG[知识检索：Milvus Dense + BM25 / RRF]
  Agent --> Tools[内置和 HTTP 工具]
  Agent --> LLM[统一 LLM 接入层]
  RAG --> Embed[统一向量化客户端]
  API --> DB[(MySQL)]
  API --> Redis[(Redis)]
  API --> MinIO[(MinIO)]
  RAG --> Milvus[(Milvus)]
  LLM --> DeepSeek[DeepSeek / OpenAI 兼容供应商]
  Embed --> Bailian[阿里云百炼兼容接口]
  API --> Audit[审计与用量记录]
```

```mermaid
sequenceDiagram
  participant U as 浏览器
  participant A as Agent Runtime
  participant R as RAG / Milvus
  participant M as 模型供应商
  participant T as 工具
  participant D as MySQL
  U->>A: POST 对话请求
  A->>R: 查询向量和全文索引
  R-->>A: RRF 排序后的片段
  A->>M: SSE 模型请求
  M-->>A: 流式 token / 工具调用
  opt 工具调用
    A->>T: 执行经过校验的工具
    T-->>A: 工具结果
    A->>M: 携带工具结果继续生成
  end
  A-->>U: conversation、token、done SSE
  A->>D: 对话和用量独立事务记录
```

## 技术栈与关键设计

| 设计 | 选择与原因 |
|---|---|
| 领域分层 | `api → service → repository → model/schema` 分离接口、业务和持久化。 |
| 流式协议 | 用 SSE 传输单向生成事件，浏览器可直接消费并支持取消。 |
| 知识索引 | 每个知识库独立 Milvus collection，隔离维度与索引生命周期。 |
| 混合检索 | Dense 与 BM25 排名用 RRF 融合，避免不同检索分数不可比。 |
| 用量记录 | 独立会话和事务写入，业务事务回滚时保留真实调用记录。 |
| API Key | 高熵随机 Key 仅创建时返回，数据库只保留 SHA-256 摘要。 |
| HTTP 工具 | 阻止访问私网与本机地址，降低 SSRF 风险。 |
| 后台作业 | 多 worker 的汇总、告警和清理用 Redis 锁协调；任务执行依赖进程，异常重试和调度能力弱于专用队列。 |

## 快速开始

### Docker 一键部署

需要 Docker Compose v2。首次启动会从示例创建 `.env` 并停止，方便你填写模型密钥和管理员密码；脚本仅在指定安全项为空时生成密钥。

```powershell
./scripts/init.ps1
```

macOS / Linux：

```bash
chmod +x scripts/init.sh
./scripts/init.sh
```

访问 `http://localhost:8088`。如需从空白目录验证完整流程，请先安装 Python 3.12、Node 24 和 Docker；初始化脚本会等待服务健康、迁移数据库并创建管理员。演示数据是可选项，会处理知识库并请求配置的向量化服务。

### 本地开发

1. 复制 `.env.example` 为 `.env`，设置 MySQL、Redis、MinIO、JWT、Fernet 和管理员密码；需要真实模型调用时再填写模型 API Key。
2. 启动开发中间件：`docker compose -f docker/docker-compose.yaml --project-directory . up -d`。
3. 安装 Python 依赖：`python -m pip install -r requirements-dev.txt`。
4. 数据库迁移和管理员：`python -m alembic upgrade head`、`python -m scripts.seed_admin`。
5. 启动后端：`python -m uvicorn src.main:app --reload --port 8080`。
6. 在 `app/` 执行 `npm ci` 和 `npm run dev`。前端始终连接真实后端，不提供 Mock 模式。

## 配置

`.env.example` 是配置项清单；下表列出主要类别。生产数据库、口令、密钥与模型凭据只从 `.env` 读取。

| 类别 | 变量 |
|---|---|
| 应用 | `APP_NAME`、`APP_ENV`、`APP_DEBUG`、`LLM_FAKE_MODE`、`CORS_ORIGINS`、`TRUST_PROXY_HEADERS`、`AUDIT_RETENTION_DAYS` |
| 数据库与缓存 | `DB_HOST`、`DB_PORT`、`DB_USER`、`DB_PASSWORD`、`DB_NAME`、`REDIS_HOST`、`REDIS_PORT`、`REDIS_PASSWORD`、`REDIS_DB` |
| 文件与检索 | `MINIO_*`、`MILVUS_URI`、`MILVUS_TOKEN`、`MILVUS_COLLECTION_PREFIX`、`KB_MAX_FILE_MB`、`KB_INDEX_CONCURRENCY` |
| 身份与管理员 | `JWT_SECRET_KEY`、`JWT_EXPIRE_MINUTES`、`ENCRYPTION_KEY`、`ADMIN_USERNAME`、`ADMIN_PASSWORD`、`ADMIN_EMAIL` |
| 模型与预算 | `DEEPSEEK_*`、`EMBEDDING_*`、`MONTHLY_BUDGET_CNY` |
| 部署 | `MYSQL_ROOT_PASSWORD`、`MINIO_ROOT_USER`、`MINIO_ROOT_PASSWORD`、`FRONTEND_PORT`、`UVICORN_WORKERS` |

`LLM_FAKE_MODE=true` 返回确定性假回答与向量，只用于隔离测试；应用在 `APP_ENV=prod` 时拒绝此模式。

## 测试与质量检查

```bash
python -m pytest -q                 # 默认排除 live 测试
python -m pytest -m live -q         # 可计费真实服务测试，谨慎运行
python -m ruff check .
cd app
npx tsc -b
npm run lint
npm test
npm run build
npm run e2e                        # 需要 chenguang_e2e、Redis DB 15 和 E2E_ADMIN_PASSWORD
```

E2E 通过 `scripts/seed_e2e.py` 建立 `chenguang_e2e`、迁移并准备管理员、示例模型和固定验证码；聊天和向量化由假模式实现，不调用模型 API。E2E 冒烟测试用例不加入 CI 必跑队列，CI 提供手动工作流。

## 目录

```text
src/                    FastAPI 后端与领域模块
app/src/                React 控制台、API 客户端和页面
alembic/                数据库迁移与迁移说明
docker/                 开发/生产 Compose 与后端入口脚本
scripts/                初始化、种子、演示和 E2E 脚本
docs/tasks/             01–08 开发任务和逐项交付说明
```

## 已知限制

- 后台任务由应用进程定时触发并由 Redis 锁协调，没有持久任务队列；长任务恢复与精细重试能力有限。
- 邮件或企业微信告警通知没有实现；告警事件 API 是后续通知渠道的接入点。
- 自动化测试不覆盖真实模型和向量化额度；真实测试标记为 `live`。
- 未提供 Kubernetes、TLS 证书和高可用部署方案。

## 截图与重新生成

运行 `npm run e2e` 会在完成冒烟流程时重新生成五张截图。需要单独重截时，启动 Playwright 浏览器、登录假模式演示管理员，在目标页面调用 `page.screenshot({ path: 'docs/images/<page>.png', fullPage: true })`。

## 致谢与贡献

本项目基于课程项目[辰光 Agent 平台](https://gitee.com/leifengyang/chenguang-agent-platform)扩展，新增 RAG 与工具型 Agent 运行时、模型接入和费用观测、审计/API Key/告警/安全加固、Docker 部署和 CI。保留原项目 LICENSE。

欢迎提交问题和改进。Gitee 是课程上游地址；课程任务明确要求的 GitHub Actions 文件已加入，但此仓库不会自动推送或变更 remote。若需迁移到 GitHub，请自行新建仓库后检查 remote 并推送。
