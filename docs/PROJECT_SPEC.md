# 辰光 Agent 平台 — 项目说明

## 项目定位

辰光 Agent 平台是一个面向企业内部知识与工作流的 Agent 管理和运行平台。当前仓库覆盖身份权限、模型供应商、Prompt、RAG 知识库、工具执行、Agent 生命周期、对话观测、费用统计和系统运维。

## 当前实现

| 模块 | 已实现能力 |
|---|---|
| 身份与权限 | JWT、验证码、RBAC、权限 Redis 缓存、登录防爆破、登出吊销、个人资料与密码管理。 |
| 模型 | 供应商与模型配置、连通测试、统一聊天/流式/向量化客户端和用量费用记录。 |
| Prompt | 草稿、发布、版本历史与回滚。 |
| 知识库 | 文件上传、解析、分块、向量索引、BM25、RRF 混合检索、重建索引。 |
| 工具与 Agent | 内置与 HTTP 工具、SSRF 防护、Agent 发布/回滚、RAG + 工具流式运行时。 |
| 对话与统计 | 持久化对话、反馈、导出、日汇总、用量/费用/评估看板。 |
| 系统运维 | API Key 开放接口、审计、告警、白名单系统设置、安全响应头和请求 ID。 |
| 交付 | Docker Compose 生产配置、Windows/Linux 初始化脚本、GitHub Actions、Vitest 和 Playwright E2E。 |

前端必须连接真实后端；Mock 目录和切换开关已移除。E2E 使用 `chenguang_e2e` 与 Redis DB 15，并通过 `LLM_FAKE_MODE` 生成确定性聊天和向量结果。

## 架构与目录

- `src/core/`：配置、异常、通用模型/schema、认证依赖。
- `src/infra/`：数据库、Redis、MinIO、Milvus、模型和向量化客户端。
- `src/modules/<domain>/`：按领域组织 API、service、repository、model 和 schema。
- `app/src/`：React 19 + TypeScript 单页应用、按路由分割页面、API 客户端与 SSE。
- `alembic/`：追加式数据库迁移。迁移正文说明见 `alembic/README`。
- `scripts/`：管理员/演示数据、生产初始化与 E2E 环境初始化脚本。

## 运行和验证

完整安装说明见仓库根目录 [README](../README.md)。本地主要检查命令：

```bash
python -m pytest -q
python -m ruff check .
cd app && npx tsc -b && npm run lint && npm test && npm run build
```

真实模型和向量化调用只在显式运行的 `live` 测试中发生。E2E 单独运行：先配置 `E2E_ADMIN_PASSWORD`，再在 `app/` 执行 `npm run e2e`；初始化脚本只允许清理并重建专用 `chenguang_e2e` 数据库和 Redis DB 15。

## 安全与运行边界

- `.env` 仅存放本机数据库、密钥和服务凭据，不应提交。
- 生产启动要求长度至少 32 的 `JWT_SECRET_KEY`、有效 Fernet `ENCRYPTION_KEY`、`APP_DEBUG=false`，且禁止 `LLM_FAKE_MODE=true`。
- Open API Key 仅以 SHA-256 摘要持久化；外部接口校验 Agent 范围、运行状态、发布版本和固定窗口频率。
- API 默认 CORS 来源为本地前端；`TRUST_PROXY_HEADERS` 默认关闭。
- 后台定时作业由 Redis 锁协调，不承诺任务队列的持久调度与复杂重试。

## 已知限制

- 暂无邮件或企业微信告警发送渠道。
- 不包含 Kubernetes、TLS 证书签发和高可用集群部署。
- 默认测试排除真实供应商调用；费用模型价格需要管理员按实际供应商维护。

## 变更记录

| 任务 | 完成内容 |
|---|---|
| 01 | 安全基线、JWT 配置、RBAC 与测试隔离。 |
| 02 | Agent 配置契约、分页、迁移和密钥加密一致性。 |
| 03 | 模型接入层、聊天/向量化客户端、用量计费和模型测试页。 |
| 04 | 知识解析、向量索引、混合检索与重建流程。 |
| 05 | 工具执行、Agent 运行时、发布版本和持久化对话。 |
| 06 | 对话反馈、导出、统计汇总、工作台与费用看板。 |
| 07 | 审计、API Key Open API、告警、系统设置和安全加固。 |
| 08 | Mock 移除、类型/lint 清零、测试、E2E、Docker、CI 与交付文档。 |
