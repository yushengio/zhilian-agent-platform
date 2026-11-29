# 任务进度

由执行任务的助手维护。每开始或完成一个任务时更新。

状态取值：未开始、进行中、已完成、阻塞。

| 编号 | 任务 | 状态 | 提交 | 验收结果摘要 |
|---|---|---|---|---|
| 01 | 安全基线 | 已完成 | `3e79840` | 最终 `python -m pytest -q`：26 passed；短 JWT 密钥启动被拒绝；seed_admin 两次运行幂等（第二次新建权限/角色均为 0）；print 与旧 JWT 硬编码扫描无匹配。初始 pytest 收集曾因 docker/mysql/data/mysql.sock 的 WinError 1920 失败，新增 pytest.ini 后消除。 |
| 02 | 契约修复与数据一致性 | 已完成 | `0a528bb` | 最终 `python -m pytest -q`：40 passed；两份数据迁移脚本幂等测试通过；前端类型诊断由基线 204 降至 196，本任务修改的 TypeScript 文件为 0 个诊断。 |
| 03 | 大模型接入层 | 已完成 | `f162b43` | `python -m pytest -q`：56 passed、1 个 live 测试按默认标记排除；live 命令：1 passed，实测 49 token；Alembic 用量表迁移成功；seed_admin/seed_demo 重复执行幂等；前端 TypeScript 诊断与任务 02 基线一致，改动文件为 0。 |
| 04 | 知识库 RAG | 已完成 | `5527d57` | `python -m pytest -q`：77 passed、3 deselected；`python -m pytest -m live -q`：3 passed、77 deselected；Alembic 从空 `chenguang_test` 升级及 downgrade/upgrade 往返成功；Milvus 2.6.22、etcd、MinIO healthy；seed_demo 文档 completed，实测 10,188 向量 token；知识库 TS/TSX 文件 0 条诊断（全项目仍有 194 条历史诊断）；Milvus 主机端口因冲突映射为 19531/19091。 |
| 05 | 工具与 Agent 运行时 | 已完成 | | `python -m pytest -q`：99 passed、4 deselected；`python -m pytest -m live -q`：4 passed、99 deselected，实际 Agent 工具调用 772 tokens，最终 live Suite 合计 898 tokens；迁移空库升级及 downgrade/upgrade 往返成功，head=`9903938583ea`；seed_admin/seed_demo 两次运行幂等；前端 calculator 返回 9，HTTP 内网工具提示“禁止访问内网地址”，Agent 页面显示知识检索与工具调用；新增缺失的 `app/src/lib/utils.ts` 后全项目仍有 174 条历史诊断，本任务修改的 TS/TSX 文件 0 条诊断。 |
| 06 | 对话日志与数据统计 | 已完成 | `beafe77` | 最终 `python -m pytest -q`：106 passed、4 deselected；Alembic `a9e4d9176b21` 空表升级及 downgrade/upgrade 往返成功；30 天用量查询实测 59 ms（目标 <500 ms）；演示历史生成/清理 300 条，真实记录保留；浏览器验证列表分页、会话标注与点踩、评估最近点踩、工作台及统计页；`npx tsc -b` 全项目 151 条既有诊断，本任务范围 0 条。交付说明见 `delivery/06.md`。 |
| 07 | 系统管理扩展与安全加固 | 已完成 | `e2badab` | `python -m pytest -q`：118 passed、4 deselected；任务安全测试覆盖 API Key Open API 流式事件过滤、跨 Key 隔离、限流、配置化登录锁定、告警冷却/恢复和生产 debug 拒绝；Alembic `c7f78fe3a102` 在 `chenguang_test` 升级成功；seed_admin 连跑两次幂等；任务涉及前端文件 0 条类型诊断（全项目 78 条历史 Mock 诊断）。交付说明见 `delivery/07.md`。 |
| 08 | 前端收尾与交付 | 已完成 | 任务提交见 Git 历史 | 后端最终 `python -m pytest -q`：117 passed、4 deselected；`ruff check .`、`git diff --check` 和 `bash -n scripts/init.sh` 通过。前端最终 `npx tsc -b`、`npm run lint` 通过；Vitest 5 files / 11 tests；Vite 构建 90 个 JS 文件，最大 405,168 bytes。E2E 经 nginx 的逐字流式主流程 1 passed（14.6s），fake clients 使用 `chenguang_e2e` / Redis DB 15；生产路径下首页/ready=200、`/docs`、`/redoc`、`/openapi.json` 和 `/api/v1/../docs`=404。新 clone 快照中运行 `scripts/init.ps1`，Compose 7/7 healthy、seed_admin 新建 62 权限/2 角色/管理员，首页与 ready=200；演示 seed 因合成 API 密钥而选择跳过。开发 `cg-` 中间件已恢复运行。详见 `delivery/08.md`。 |

## 遗留问题

- 任务 03：当前 DeepSeek 官方定价页未列出任务要求的 `deepseek-chat`、`deepseek-reasoner` 别名，官方说明别名已停用；演示脚本按任务要求保留这两个 ID，未找到可确认的人民币价格，因此单价填 0。当前 live API 实测这两个别名仍可调用，调用有效性通过；价格需人工维护。
- 任务 04：主机 19530/9091 被其他项目的 Milvus 占用，因此 `cg-milvus` 使用主机 19531/19091，容器内仍是 19530/9091。任务开始时只读检查见到 Tiangong validation 容器运行；最后只读检查时该运行容器不再出现在列表中，未对其执行 Docker 操作，外部状态变化原因无法确认。

## 需要用户处理

- 任务 01：在本机 `.env` 中确认 `JWT_SECRET_KEY` 至少 32 个字符；本次没有读取该文件，验收使用了固定测试密钥。
- 任务 02：确认 `.env` 中的 `ENCRYPTION_KEY` 是有效 Fernet 密钥并妥善保管；本次未读取 `.env`，自动化测试使用独立测试密钥。
- 任务 03：如果需要按实际费用统计，请在模型管理中为 DeepSeek 模型填写人民币单价；当前种子数据将单价设为 0，避免将旧别名的价格猜测写入数据库。
- 任务 04：本机 `.env` 未读取或修改；如其中已显式配置 `MILVUS_URI`，需手动确认设为 `http://localhost:19531`，避免连接占用 19530 的其他项目 Milvus。

## 任务 09：审查问题修复

| 分组 | 状态 | 提交 | 验收 |
|---|---|---|---|
| A 认证与安全 | 已完成 | `38b058b` | 最终 pytest：133 passed / 4 deselected；Ruff、diff check 通过；前端 tsc/lint、5 files / 11 tests 通过。新增安全回归 16 passed。 |
| B 知识库与对话运行时 | 已完成 | `36f4930` | 全量 146 passed / 4 deselected；Ruff、diff check 通过；专项 13 passed；镜像构建及无网络/非 root 词表编码通过。 |
| C 配置、统计与前端 | 已完成 | 本分组提交 | pytest 153 passed / 4 deselected；Ruff、diff check；前端 tsc/lint、6 files / 12 tests、build；Chromium 引用悬停；EXPLAIN range 索引通过。 |
| D DeepSeek 模型名与单价 | 未开始 | | |
