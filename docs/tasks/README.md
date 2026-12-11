# 开发任务总览

本目录是交给 Codex 执行的任务文档。每个任务完成后由 Claude 审代码并复跑验收，通过后才开始下一个任务。

## 任务顺序

| 编号 | 任务 | 依赖 | 主要产出 |
|---|---|---|---|
| 01 | [安全基线](01-安全基线.md) | 无 | 全接口鉴权、RBAC 校验、JWT 配置化、初始化脚本、测试基建 |
| 02 | [契约修复与数据一致性](02-契约修复与数据一致性.md) | 01 | Agent 配置不再丢失、回滚可用、统一分页、Key 加密、时区 |
| 03 | [大模型接入层](03-大模型接入层.md) | 02 | 统一 LLM 和向量化客户端、用量与费用记录、供应商连通测试、模型对话测试页 |
| 04 | [知识库 RAG](04-知识库RAG.md) | 03 | Milvus、文档解析与分块、向量化、混合检索、检索测试 |
| 05 | [工具与 Agent 运行时](05-工具与Agent运行时.md) | 04 | 工具执行器、Agent 流式对话（RAG + 工具调用）、对话持久化、Agent 测试页 |
| 06 | [对话日志与数据统计](06-对话日志与数据统计.md) | 05 | 对话日志、反馈、用量与费用统计、工作台、ECharts 图表 |
| 07 | [系统管理扩展与安全加固](07-系统管理扩展与安全加固.md) | 06 | 审计日志、API Key 与开放接口、权限缓存、登录防爆破 |
| 08 | [前端收尾与交付](08-前端收尾与交付.md) | 07 | 移除 Mock 层、类型错误清零、Docker 一键部署、CI、README |
| 11 | [提示词变量替换](11-提示词变量替换.md) | 10 | 按对应文档验收 |
| 12 | [工具接入扩展](12-工具接入扩展.md) | 11 | 按对应文档验收 |
| 13 | [压测与效率实测](13-压测与效率实测.md) | 12 | 按对应文档验收 |
| 14 | [作品集整理](14-作品集整理.md) | 13 | 按对应文档验收 |
| 15 | [项目更名](15-项目更名.md) | 14 | 智链 / zhilian品牌、运行配置与目录统一 |
| 16 | [更名收尾](16-更名收尾.md) | 15 | 文档校正、重复测试隔离和远端交付 |

## 所有任务共用的约定

### 环境

| 项 | 值 |
|---|---|
| Python | 已安装的 Python 3.12 环境，使用 `python` 命令 |
| Node | 24.x，前端在 `app/`，依赖已安装 |
| 工作目录 | 项目根目录 |
| 中间件 | Docker 容器统一使用 `cg-` 前缀，compose 项目名 `zhilian`，文件 `docker/docker-compose.yaml`。启动：`docker compose -f docker/docker-compose.yaml --project-directory . up -d` |
| 后端 | `python -m uvicorn src.main:app --port 8080` |
| 前端 | `cd app && npm run dev`（5173 端口），`app/.env.local` 已设置 `VITE_USE_MOCK=false`、`VITE_API_BASE=http://localhost:8080/api/v1` |

这台机器上还有其他项目的 Docker 容器（前缀 `qy-`、`sp-`、`tiangong-`）。**不要启动、停止、修改或删除它们。**

### 密钥与配置

- `.env` 中有真实的 DeepSeek 和百炼 API Key。**不要输出、复制、提交 `.env` 的内容**，需要确认某个变量时只检查是否为空。
- 需要新增环境变量时：在 `src/core/config.py` 的 `Settings` 中声明（带默认值）、在 `.env.example` 中加占位符，并在交付说明中提醒用户手动写入 `.env`。不要自己修改 `.env`。

### 真实 API 调用的额度控制

DeepSeek 按量计费，百炼向量化有 100 万 token 免费额度。

- 自动化测试**一律不调用真实的大模型和向量化接口**，用 mock 或假的客户端替代。
- 需要验证真实接口时，写成标记为 `@pytest.mark.live` 的测试，默认跳过（`pytest.ini` 中配置 `addopts = -m "not live"`），在交付前手动运行一次：`python -m pytest -m live -q`。
- live 测试使用最短的输入（几个字），对话类请求设置 `max_tokens` 不超过 50。整个任务的 live 测试累计消耗应控制在几千 token 以内。

### 数据库

- 表结构变更必须通过 Alembic 迁移：先 `python -m alembic revision --autogenerate -m "描述"`，**人工检查**生成的脚本（尤其是 NOT NULL 列要有 `server_default`，以免已有数据的表迁移失败），再 `python -m alembic upgrade head`。
- 新模型文件要在 `alembic/env.py` 中导入，测试的建表逻辑也要能导入到它。
- 测试使用 `zhilian_test` 库和 Redis 15 号库（见任务 01 的 `test/conftest.py`），不得读写开发库。

### 代码风格

- 遵循现有分层：`api.py → service.py → repository.py → model.py / schema.py`，新模块放在 `src/modules/<name>/`，跨模块的基础设施放在 `src/infra/`。
- 统一响应用 `ResponseSchema`，业务错误抛 `BizException`，认证失败抛 `AuthException`，无权限抛 `PermissionDeniedException`。
- 新增接口必须加权限依赖；新增的权限编码加到 `src/modules/permission/constants.py`，`scripts/seed_admin.py` 重新运行后会自动补齐。
- 同步阻塞的调用（MinIO、Milvus 的同步客户端、文件解析）在异步代码里用 `asyncio.to_thread` 包装。
- 日志用 `loguru`，不得记录密钥、token、密码、验证码。
- 后端 API 字段统一使用 snake_case。前端类型与后端保持一致，不做 camelCase 转换。
- 不删除现有中文注释；新增代码的注释用中文。

### 连续执行模式

任务 01 到 08 可以在同一个会话中连续执行，必须遵守：

2026-11-29 用户追加授权：验收通过后可向本仓库 GitHub 远端推送工作分支、创建 PR 并跟进 CI。该授权覆盖本文件及历史任务文档中的禁止 push 约定。main 的直接推送、强制推送和远端分支删除仍需用户另行授权。

- 在分支 `codex/all-tasks` 上工作（不存在就创建）。**本节规则覆盖各任务文档里"不要 `git commit`"的要求**：每个任务的验收全部通过后，提交一次，提交信息格式为 `任务 0X：<任务标题>`。**仍然禁止 `git push`。**
- 严格按 01 → 08 的顺序，不得跳过或并行。
- **某个任务的验收没有全部通过时，不要提交，不要开始下一个任务。** 继续修复；确实无法解决时停止，在进度文件中写明卡在哪里、已经尝试了什么，然后结束。
- 维护进度文件 `docs/tasks/PROGRESS.md`：每开始或完成一个任务时更新，记录任务状态（未开始、进行中、已完成、阻塞）、提交哈希、验收结果摘要、遗留问题。上下文被压缩或会话重启后，先读这份文件和对应任务文档再继续，不要凭印象。
- 每个任务的交付说明（第 6 节或"交付说明"一节要求的内容）写入 `docs/tasks/delivery/0X.md` 并随该任务一起提交。
- 开始每个任务前运行一次 `python -m pytest -q`，确认前面任务的测试仍然全部通过；失败说明前一个任务有回归，先修复。
- 任何需要用户手动操作的事项（如新增环境变量），累积写在 `docs/tasks/PROGRESS.md` 的"需要用户处理"一节，不要停下来等待。

### 每个任务都要遵守

- 不要 `git push`。单任务模式下也不要 `git commit`；连续执行模式见上一节。
- 不修改任务文档没有提到的文件；确实需要时在交付说明中写明原因。
- 交付说明包含：改动文件清单、验收结果（命令输出摘要）、新增环境变量、取舍和未完成项。
