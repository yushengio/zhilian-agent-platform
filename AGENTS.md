# 仓库协作规则（给 AI 编码助手）

本项目是"辰光Agent平台"：FastAPI + 异步 SQLAlchemy + MySQL 的后端（`src/`），React + TypeScript 的前端（`app/`）。

## 开发任务

开发任务在 `docs/tasks/` 下，先读 `docs/tasks/README.md`（共用约定），再读具体任务文档。任务按编号顺序执行，进度记录在 `docs/tasks/PROGRESS.md`。

## 不可违反的规则

1. **不要读取、输出、复制或修改 `.env`。** 里面有真实的 API Key。需要确认变量时，只检查是否为空。
2. **允许验收通过后向本仓库 GitHub 远端推送工作分支，并创建 PR、运行和跟进 CI。** 用户已于 2026-11-29 授权。禁止强制推送、删除远端分支或直接推送 main，除非用户另行明确授权。提交规则见 `docs/tasks/README.md` 的"连续执行模式"。
3. **只操作名字以 `cg-` 开头的 Docker 容器。** 本机还有其他项目的容器（`qy-`、`sp-`、`tiangong-` 前缀），不要启动、停止、修改或删除。
4. **自动化测试不得调用真实的大模型和向量化接口**，用 mock。真实调用写成 `@pytest.mark.live`，默认跳过，累计消耗控制在几千 token 以内。
5. **测试不得读写开发库 `chenguang`**，使用 `chenguang_test` 库和 Redis 15 号库。
6. 不修改任务文档以外、也不在任务范围内的文件。需要时在交付说明里写明原因。

## 环境

- Python：`D:\App\miniconda3\envs\chenguang\python.exe`（3.12）。没有激活环境时，用完整路径调用。
- 运行测试：`python -m pytest -q`（在项目根目录）。
- 启动后端：`python -m uvicorn src.main:app --port 8080`。
- 前端：`cd app && npm run dev`（5173 端口）。
- 中间件：`docker compose -f docker/docker-compose.yaml --project-directory . up -d`。
- Windows 环境，Shell 为 PowerShell，注意路径分隔符和命令语法差异。
- 访问 GitHub 等外网时本机有代理（Clash，端口以实际监听为准）；国内镜像不可用时再考虑代理。

## 代码约定

- 后端分层：`api.py → service.py → repository.py → model.py / schema.py`，模块放在 `src/modules/<name>/`，基础设施放在 `src/infra/`。
- 统一响应 `ResponseSchema`；业务错误抛 `BizException`。字段一律 snake_case。
- 表结构变更必须走 Alembic 迁移，生成后人工检查；NOT NULL 新列要带 `server_default`。
- 同步阻塞调用（MinIO、Milvus、文件解析）在异步代码里用 `asyncio.to_thread`。
- 日志用 `loguru`，不得记录密钥、token、密码、验证码。
- 保留现有中文注释；新增注释用中文。
- 不要用 `// @ts-ignore`、`as any` 绕过前端类型错误。

## 交付要求

声明"完成"之前必须实际运行验收命令，并在交付说明中贴出真实的输出摘要。不要写"应该可以"或"已通过"而没有证据。
