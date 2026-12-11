# 任务进度

由执行任务的助手维护。每开始或完成一个任务时更新。

状态取值：未开始、进行中、已完成、阻塞。

| 编号 | 任务 | 状态 | 提交 | 验收结果摘要 |
|---|---|---|---|---|
| 01 | 安全基线 | 已完成 | `3e79840` | 最终 `python -m pytest -q`：26 passed；短 JWT 密钥启动被拒绝；seed_admin 两次运行幂等（第二次新建权限/角色均为 0）；print 与旧 JWT 硬编码扫描无匹配。初始 pytest 收集曾因 docker/mysql/data/mysql.sock 的 WinError 1920 失败，新增 pytest.ini 后消除。 |
| 02 | 契约修复与数据一致性 | 已完成 | `0a528bb` | 最终 `python -m pytest -q`：40 passed；两份数据迁移脚本幂等测试通过；前端类型诊断由基线 204 降至 196，本任务修改的 TypeScript 文件为 0 个诊断。 |
| 03 | 大模型接入层 | 已完成 | `f162b43` | `python -m pytest -q`：56 passed、1 个 live 测试按默认标记排除；live 命令：1 passed，实测 49 token；Alembic 用量表迁移成功；seed_admin/seed_demo 重复执行幂等；前端 TypeScript 诊断与任务 02 基线一致，改动文件为 0。 |
| 04 | 知识库 RAG | 已完成 | `5527d57` | `python -m pytest -q`：77 passed、3 deselected；`python -m pytest -m live -q`：3 passed、77 deselected；Alembic 从空 `zhilian_test` 升级及 downgrade/upgrade 往返成功；Milvus 2.6.22、etcd、MinIO healthy；seed_demo 文档 completed，实测 10,188 向量 token；知识库 TS/TSX 文件 0 条诊断（全项目仍有 194 条历史诊断）；Milvus 主机端口因冲突映射为 19531/19091。 |
| 05 | 工具与 Agent 运行时 | 已完成 | | `python -m pytest -q`：99 passed、4 deselected；`python -m pytest -m live -q`：4 passed、99 deselected，实际 Agent 工具调用 772 tokens，最终 live Suite 合计 898 tokens；迁移空库升级及 downgrade/upgrade 往返成功，head=`9903938583ea`；seed_admin/seed_demo 两次运行幂等；前端 calculator 返回 9，HTTP 内网工具提示“禁止访问内网地址”，Agent 页面显示知识检索与工具调用；新增缺失的 `app/src/lib/utils.ts` 后全项目仍有 174 条历史诊断，本任务修改的 TS/TSX 文件 0 条诊断。 |
| 06 | 对话日志与数据统计 | 已完成 | `beafe77` | 最终 `python -m pytest -q`：106 passed、4 deselected；Alembic `a9e4d9176b21` 空表升级及 downgrade/upgrade 往返成功；30 天用量查询实测 59 ms（目标 <500 ms）；演示历史生成/清理 300 条，真实记录保留；浏览器验证列表分页、会话标注与点踩、评估最近点踩、工作台及统计页；`npx tsc -b` 全项目 151 条既有诊断，本任务范围 0 条。交付说明见 `delivery/06.md`。 |
| 07 | 系统管理扩展与安全加固 | 已完成 | `e2badab` | `python -m pytest -q`：118 passed、4 deselected；任务安全测试覆盖 API Key Open API 流式事件过滤、跨 Key 隔离、限流、配置化登录锁定、告警冷却/恢复和生产 debug 拒绝；Alembic `c7f78fe3a102` 在 `zhilian_test` 升级成功；seed_admin 连跑两次幂等；任务涉及前端文件 0 条类型诊断（全项目 78 条历史 Mock 诊断）。交付说明见 `delivery/07.md`。 |
| 08 | 前端收尾与交付 | 已完成 | 任务提交见 Git 历史 | 后端最终 `python -m pytest -q`：117 passed、4 deselected；`ruff check .`、`git diff --check` 和 `bash -n scripts/init.sh` 通过。前端最终 `npx tsc -b`、`npm run lint` 通过；Vitest 5 files / 11 tests；Vite 构建 90 个 JS 文件，最大 405,168 bytes。E2E 经 nginx 的逐字流式主流程 1 passed（14.6s），fake clients 使用 `zhilian_e2e` / Redis DB 15；生产路径下首页/ready=200、`/docs`、`/redoc`、`/openapi.json` 和 `/api/v1/../docs`=404。新 clone 快照中运行 `scripts/init.ps1`，Compose 7/7 healthy、seed_admin 新建 62 权限/2 角色/管理员，首页与 ready=200；演示 seed 因合成 API 密钥而选择跳过。开发 `cg-` 中间件已恢复运行。详见 `delivery/08.md`。 |

## 遗留问题

- 任务 03：当前 DeepSeek 官方定价页未列出任务要求的 `deepseek-chat`、`deepseek-reasoner` 别名，官方说明别名已停用；演示脚本按任务要求保留这两个 ID，未找到可确认的人民币价格，因此单价填 0。当前 live API 实测这两个别名仍可调用，调用有效性通过；价格需人工维护。
- 任务 04：主机 19530/9091 被其他项目的 Milvus 占用，因此 `cg-milvus` 使用主机 19531/19091，容器内仍是 19530/9091。任务开始时只读检查见到 Tiangong validation 容器运行；最后只读检查时该运行容器不再出现在列表中，未对其执行 Docker 操作，外部状态变化原因无法确认。

## 需要用户处理

- 任务11–14最终push前：用户已接受历史凭据保留风险；本地实现、作品集与验收全部完成后，必须提醒用户手动清理 `.env` 敏感值。收到用户确认前不push、不创建本轮PR；确认后推送 `codex/resume-upgrade`、创建草稿PR并跟进CI。助手不读取或修改 `.env`，不改写历史。

- 本轮续审E：新增日汇总币种迁移`e106c8d92a41`已在测试库验证，未在开发库执行。维护时先备份开发库，再正常`python -m alembic upgrade head`，不要stamp代替DDL；有完整原始账单的日期可用`scripts.rebuild_stats --from YYYY-MM-DD --to YYYY-MM-DD`重建分币种派生统计。历史错误模型币种若存在，需逐条明确真实币种后使用`scripts.repair_model_config`的dry-run/apply（可CAS回滚），无凭据账单继续UNKNOWN。本轮没有要求新增.env变量。

- 已完成（2026-11-29用户授权后续处理）：本机开发库已升级并校准至c7f78fe3a102(head)，后端重启后6项业务读接口与就绪检查均200。

- 已完成（2026-11-29）：用户确认已自行修改本机.env模型配置；开发库实查模型/供应商/用户为空，无旧名称记录，现已初始化Flash/Pro、正确单价、Flash默认及管理员。无需再手动处理这两项。
- 任务 09-D：首轮 live 超出原500 token限额，历史消耗2767；用户随后明确授权追加最多3000。补验消耗391+729=1120，最终4项live全部通过；该授权已用于补验，无需用户再次确认。

- 任务 01：在本机 `.env` 中确认 `JWT_SECRET_KEY` 至少 32 个字符；本次没有读取该文件，验收使用了固定测试密钥。
- 任务 02：确认 `.env` 中的 `ENCRYPTION_KEY` 是有效 Fernet 密钥并妥善保管；本次未读取 `.env`，自动化测试使用独立测试密钥。
- 任务 03旧单价事项已由任务09与本机初始化处理：Flash输入/输出每1K为0.002/0.008 CNY，Pro为0.009/0.027 CNY。
- 任务 04：本机 `.env` 未读取或修改；如其中已显式配置 `MILVUS_URI`，需手动确认设为 `http://localhost:19531`，避免连接占用 19530 的其他项目 Milvus。

## 任务 09：审查问题修复

| 分组 | 状态 | 提交 | 验收 |
|---|---|---|---|
| A 认证与安全 | 已完成 | `38b058b` | 最终 pytest：133 passed / 4 deselected；Ruff、diff check 通过；前端 tsc/lint、5 files / 11 tests 通过。新增安全回归 16 passed。 |
| B 知识库与对话运行时 | 已完成 | `36f4930` | 全量 146 passed / 4 deselected；Ruff、diff check 通过；专项 13 passed；镜像构建及无网络/非 root 词表编码通过。 |
| C 配置、统计与前端 | 已完成 | `2c715e9` | pytest 153 passed / 4 deselected；Ruff、diff check；前端 tsc/lint、6 files / 12 tests、build；Chromium 引用悬停；EXPLAIN range 索引通过。 |
| D DeepSeek 模型名与单价 | 已完成 | `927f5ce` | 最终pytest 162 passed / 4 deselected；Ruff、diff check；前端tsc/lint/12 tests/build通过；live 4 passed，用量729，追加累计1120/3000；独立代码复核通过。 |


### 09-D 初次阻塞记录（2026-11-29，后续已获授权并解决）

- 已完成未提交：Flash/Pro 模型名、每1K高峰未命中单价、默认配置和测试名称更新；普通 DeepSeek 对话显式关闭默认思考，以支持20 token的最终回答；mock回归4 passed。
- 已尝试：缩短 Agent 系统提示，max_tokens 从100降到20；缩短知识库 live 文件；增加整套 live 用量累计检查。
- 实际 `python -m pytest -m live -q -s --tb=short`：3 passed、1 failed、157 deselected，另有4个累计预算断言 teardown errors。Agent 用例未出现预期的 get_current_time tool_call；其用量记录2674，知识库向量/查询44，普通对话/流式/向量49，累计2767。DeepSeek /models 连通成功，返回2模型；Flash普通及流式各16 token，单次输出上限20。
- 原因与限制：只限制单次输出，没有在工具循环前约束累计输入；事后预算断言不能阻止超额。失败响应未保留，工具失败的具体根因仍需诊断，不能据此断言一定是输出截断。已停止一切真实调用，不隐藏失败、不降低验收口径、不提交D。
- 后续真实验收需要额外预算授权；在此之前只能进行离线复核。本轮未push、未修改根.env或历史Alembic；任务10文档保留未跟踪。

- 停止live后的最终离线验收：157 passed / 4 deselected（33.82s）；Ruff、diff check通过。D依旧阻塞，未提交。
- 按此前启动服务要求：cg中间件运行；前端5173、后端8080已启动，首页/health均200。但开发服务启动时文档恢复报OperationalError，统计/告警/审计/API Key后台任务报ProgrammingError；仅服务进程启动，不能声明开发库业务完整可用，未擅自更改开发库或历史迁移。


### 09-D 补验记录（2026-11-29）

- 用户明确回复“允许追加最多 3000 token，继续补验”，替代后续真实调用的原剩余额度限制；原2767超额事实保留。
- 离线复现：stream返回工具调用且finish_reason=length时，客户端原会向运行时交付残缺参数；新增失败回归后修复为立即中文报错，记录真实用量与output_limit错误，不启动后续循环。此为低输出上限导致异常消费的必要保护，未新增产品功能。
- 新增test/live_budget.py与发送前SDK拦截，按序列化输入字节+128协议余量+最大输出保守预留（这是保护性估算，非供应商账单精确计数），并保留事后真实用量断言；默认额度500，临时补验显式--live-token-budget；mock验证超预算对话/向量都不会进入网络方法。
- 获授权后第一次完整补验：391 token，3 passed / 1 failed；确认Agent工具在20输出上限触发length并被新保护立即阻断。
- 既有Agent工具live使用仓库共用约定以内的max_tokens=50、测试工具无参schema，保留真实工具调用、最终回答、持久化和用量断言；D组普通/流式新模型smoke仍max_tokens=20，未调整01–08验收口径。
- 最终命令：python -m pytest -m live -q -s --tb=short --live-token-budget=2609 → 4 passed, 160 deselected in20.09s。Agent636，RAG44，chat/stream/embedding49，合计729。追加额度总用量391+729=1120/3000；本任务全部live历史消耗2767+1120=3887，不把首轮超额伪装为500以内。
- 本地开发库只读排查：alembic_version=d858feccac09，缺少llm_usage_logs/api_keys/system_settings等后续表；未擅自迁移开发库。前后端与cg中间件运行，/health/ready各依赖均true，但该开发库仍需正常升级迁移才可使用完整业务。

- D最终复核发现并修复截断路径的终端/消息用量丢失：LLMOutputLimitError携带当轮用量，runtime将其计入结束事件并新建错误消息，保留此前成功工具轮。新增mock联调首轮/后续轮截断两组回归。独立只读复核确认原Important已解决，无新增Critical/Important。
- 最终离线全量：162 passed,4 deselected in39.00s；Ruff All checks passed，diff check通过。前端最终tsc、lint、6files/12tests、build全部退出0（18:29复跑）。最后live成功运行发生于只影响截断错误分支的账单传递修复前；成功路径未再变动，错误路径由上述完整mock联调验证，不重复消耗真实额度。


### 本机环境后续处理（2026-11-29，用户明确授权）

- 用户确认根.env已手动修改，授权处理开发库升级及旧模型。本轮未直接读、输出、复制或修改根.env；应用仍通过正常Settings机制加载配置。
- 实查开发库zhilian为旧schema（d858feccac09），用户、模型、供应商均0，故无需删除/重命名旧记录。
- 停止项目后端进行维护，操作前备份：`.cache/chenguang-before-upgrade-20261129-184014.sql`，21672 bytes，Git忽略，不提交备份。
- 运行alembic upgrade head完成DDL后发现marker仅停a9e4d9176b21；定位GET_LOCK触发SQLAlchemy autobegin，使最后版本标记在连接关闭时回滚。修复alembic/env.py获取锁后commit（MySQL命名锁属于连接，commit不释放），不修改任何历史revision。
- 新test/test_migration_runner.py仅在zhilian_test执行stamp head持久化回归：旧代码失败，修复后通过。所有自动化测试仍只使用zhilian_test/Redis15。
- 维护核对25个ORM表及全部列、c7新增索引、password_version非空默认0、会话API Key SET NULL外键均完整后，使用alembic stamp head校准已完成DDL的marker；再upgrade head无新增DDL，current=c7f78fe3a102(head)。
- 初始化管理员62权限、2角色、新管理员1（密码来自已有ADMIN_PASSWORD，不输出）；DeepSeek供应商1、模型2。Flash默认：每1K输入0.002/输出0.008；Pro：输入0.009/输出0.027；均CNY、1M上下文。
- 后端重启后待恢复文档0，不再出现之前缺表错误；ready四个依赖全部true。维护读核对models/settings/dashboard/stats/conversations/api-keys/audit-logs HTTP200、code200，前端5173 HTTP200。
- 最终python -m pytest -q：163 passed,4 deselected in37.29s；Ruff All checks passed；diff check通过。本次没有新增真实大模型或向量API调用。迁移入口修复和说明作为本次后续工作留在工作区，不改写已完成的四组提交，不push。

- 本机后续迁移修复经独立只读复核，无Critical/Important；回归补充动态读取head、超时终止并回收子进程，专项1 passed in6.92s，最终Ruff通过。开发库current再次确认c7f78fe3a102(head)，前后端8080/5173仍在监听。


## 任务10：补充审查问题修复

用户确认文档只有E/F，按E→F8格式化独立提交→F逻辑修复执行，A–D为已完成09。E安全已完成；F8格式化已独立提交；F逻辑及最终验收已完成。上一轮alembic/env.py与test/test_migration_runner.py待纳入F7，delivery/09.md现有补充保留。本次不读取根.env、不push、不调用真实模型，测试仅zhilian_test/Redis15。

- 10-E安全已完成：pytest180 passed/4 deselected in43.35s；Ruff通过；前端tsc/lint/7files14tests/build通过。提交0653af7；F8格式化独立提交a341fb1。

F8格式化阶段已完成：Prettier与eslint-config-prettier、单引号/分号/100列/trailingComma all、format/format:check脚本和CI检查。纯格式化覆盖app/src和前端配置/e2e，不含行为拆分；format:check、tsc、lint、7files14tests、build退出0；后端代码未在此阶段改动（E组180passed）。先独立提交再进行F逻辑。


- 10-F逻辑已完成：F1–F11均已实现，含SQL评估/资源删除保护/移除虚假设置/告警校验/迁移锁/组件拆分/统一交互/SSE/API Key管理。审查补E1模型SDK禁止重定向及E5 AnyIO断开回收；追加专项57 passed，前端阶段25tests通过。最终全量203 passed/4 deselected（50.70s）；Ruff/diff check通过；前端tsc/lint/format:check、11files/26tests、build通过；Chromium4passed（全API模拟，不读写开发库/真实模型）。独立复核无遗留问题。F提交见Git历史“任务 10-F：功能与数据正确性”。


| 任务10分组 | 状态 | 提交 | 验收 |
|---|---|---|---|
| E 安全 | 已完成 | `0653af7` | 180 passed/4 deselected，前端14tests及构建通过；SDK重定向/AnyIO取消边界补验纳入F。 |
| F8 纯格式化 | 已完成 | `a341fb1` | format:check/tsc/lint/14tests/build通过，独立提交。 |
| F 功能与数据正确性 | 已完成 | 见Git历史 | 后端203 passed/4 deselected；Ruff/diff check；前端26tests及tsc/lint/format/build；Chromium4passed（API模拟）；复核通过。 |

任务10没有新增环境变量、历史迁移修改或真实API消耗，无新增用户手动处理事项。详细逐条清单及范围说明见delivery/10.md。

- 交付时已重启本项目后端加载新代码：8080/health/ready HTTP200，mysql/redis/minio/milvus均true；前端5173 HTTP200。本任务未执行任何真实模型或向量请求。

## 任务 02、03、06、07 补充审查（2026-11-29）

审查版本为 `3c606da`。以下为待修问题，测试数据仅在 `zhilian_test` 和 Redis DB 15 中构造。

| 范围 | 复核结果 |
|---|---|
| Agent 配置迁移 | 原有纯嵌套配置、缺省值及 Agent/版本两次迁移的回归通过。若旧 JSON 同时含嵌套 `model` 与扁平 `system_prompt`，`migrate_config` 选择嵌套分支并以空串覆盖原提示词；两个表共用这段逻辑。没有核查开发库是否存在这种混合记录。 |
| 供应商 Key | 明文加密幂等回归通过。实测旧值为空字符串时，脚本也会将其加密。解密后仍为空，读取接口的 `has_api_key` 却变为 true。 |
| SSE | 实际模型测试端点接入假模型后，原始响应按两个 LF 分出中文内容、usage、单个 DONE 三帧，内容内换行正确转义。Chromium 将 UTF-8 响应按单字节投递，LF 收到“你”“好”两条事件；换成 CRLF 后收到零条。`sse.ts` 在单块内替换 CRLF，漏掉跨块换行符。 |
| 效果评估 | 构造昨天创建、今天产生一条点赞回复的会话。查昨天总反馈 1、每日点赞 0，查今天两者都为 0。消息统计先按会话创建日筛选，再按消息日期绘图。该页也只传 period，缺少任务 06 指定的 Agent 和模型筛选。 |
| 费用导出 | 建两个模型分别产生 2、5 元费用，筛第一个模型时页面接口为 2，同参数 CSV 为 7。前端导出只传 period，后端导出也忽略 model_id 与 agent_id。 |
| 告警规则预览 | 对五种指标核对了测试接口的当前值和样本数，预览不创建事件。每日费用 7 元、阈值 1、样本数 2、最小样本 10，预览显示不会触发，后台一次评估创建 1 条事件。任务 09 已要求每日费用豁免最小样本数。另经代码检查，document_failed 接受 Agent 范围参数，但查询统计所有文档。 |
| 告警与工作台页面 | 规则页可新建、测试、启停及删除，缺少已建规则的阈值编辑、Agent 范围和冷却时间输入。事件页固定读取前 100 条，无法访问更早事件。工作台模型失败链接指向 /analytics/usage，浏览器实测 404，实际用量页为 /analytics。最近异常也未并入任务 07 指定的未解决规则事件。 |

本轮复跑契约、统计和任务 10 功能测试共 39 passed，前端 Vitest 11 files / 26 tests。另用临时审查用例验证上述边界。Chromium 加载真实前端，将 API 流量转给使用测试库的 FastAPI 实例，覆盖全部 7 个系统管理页面及工作台、统计、业务列表和个人中心，共 19 个正常入口，另查 1 个错误链接。页面巡检无未捕获的 JavaScript 异常或 HTTP 4xx/5xx 业务请求，实际操作了告警规则创建和预览。登录、所有页面写操作和所有屏幕尺寸未逐项验收。

GitHub 远端仅列出 main，指向 `9878209`，不含本轮提交。公开 Actions 查询返回 HTTP 403 rate limit exceeded，当前版本的托管 CI 无可确认结果。本次查询到五个开发 cg 容器正在运行，生产 Compose 与其共用固定容器名，且初始化脚本会更新工作目录中的配置。本轮未在这组开发服务上运行生产初始化。历史 Windows 隔离启动的 7/7 healthy 见 `delivery/08.md`，当前提交在全新主机上的一键部署仍待验。

### 补审问题修复与后续验收

已完成。用户已授权更新 AGENTS.md，允许工作分支 push、PR 和 CI。补审问题已修复，后端 222 passed / 4 deselected，前端 39 tests 及 tsc/lint/format/build 通过，Chromium 审查重复 3 次共 12 passed。本机独立 cg-verify 生产 Compose 7/7 healthy，并经 nginx 实测登录及告警创建/编辑/测试。工作分支已推送，PR #1；最终代码 0145cf5 的 GitHub CI 后端/前端成功，E2E 5 passed，无 flaky。全新 WSL2 Linux 独立 daemon 初始零镜像/容器/卷，网络拉取和首次构建后 7/7 healthy，ready 四项全 true，nginx 登录及告警操作均通过。临时验收环境已清理，开发前后端保持可用。详细决策和证据见 delivery/supplement.md。

## 当前代码续审（2026-11-30）

- 审查状态：报告和可执行修复清单已形成，本轮不修业务代码、不提交或推送，作品集整理暂缓。报告见 `docs/reviews/2026-11-30-项目续审.md`。
- 审查版本：`codex/all-tasks`，HEAD=`04e742fa6a36467e9da8ca90bec8882ea6e38824`。该提交包含工具编辑、成功率和供应商能力修复；本次以当前实现与新测试判断，未把以上历史记录中的旧问题重复判为当前缺陷。
- 确认 14 项缺陷（7 P1 / 7 P2）：R01 工具跨主机修改保留只写旧密钥；R02 数据库聊天历史倒序；R03 工具显示名/函数名匹配错误；R04 发布/回滚不保存模型选择；R05 编辑失败索引与新正文错配；R06 启动恢复抢活锁；R07 Agent/Prompt 回滚再发布版本重号；R08 模型标识/供应商编辑静默忽略；R09 模型能力标签与客户端不一致；R10 百万计价当千计价；R11 旧保存回调抢新路由；R12 回滚可恢复已删除历史引用；R13 生成器关闭不保存部分回复；R14 混币费用直接标 CNY 相加。每项路径、行号、影响、根因、复现与回归缺口详见报告；后续按 A–F 清单修复。
- 三项修复复核：工具普通编辑及复杂 Schema/HTTP 配置、失败重试、重复提交、权限、旧 GET 隔离已验证；保留 R01/R11 边界缺陷。成功率 MySQL 和界面 0/50/100 口径通过。供应商类型集合、历史类型管理/迁移、端点清旧钥和失败更新事务验证通过，本轮未确认其新增缺陷。
- 本次新鲜基线：后端 236 passed / 4 deselected（77.62s），前端 52 tests 及 tsc/lint/format/build 通过。新增全部审查证据后的完整后端 245 passed / 1 skipped / 4 deselected / 14 xfailed（159.05s），Ruff 通过；前端 17 files / 54 passed / 1 expected fail，tsc/lint/format/build 通过；Chromium 14 passed（全 API 模拟，其中两项为错误 payload 取证）。这些 xfail/expected fail 表示缺陷尚未修复，不作为修复完成证据。工具重复调用最多6轮终止、模拟ReadTimeout与实际传入超时值另有2 passed专项。
- 原始正确行为断言：后端 `test/test_review_20261130.py --runxfail` 为 14 failed / 7 passed / 1 skipped（108.85s）；前端 R11 取消 expected-fail 为 1 failed / 2 passed。失败均在报告记录，最初测试构造/定位器错误已单列并修正。原始日志位于 `.cache/review-20261130-*`，Git 忽略。
- 两条链路：工具 API 配置/启用→真实 SDK 解析及模拟 HTTP executor→消息/ToolCallLog/确切助手用量通过（2 轮、14 token，均合成）；知识库真实 MySQL/Redis/MinIO/Milvus 上传/处理/hybrid 检索→Agent 引用回答→删除清理通过（1 passed，10.79s，首次写入后第 2 次查询可见），模型与向量 API 全部 mock。随机独立 Milvus 集合和 UUID 对象已清理，未访问开发数据。
- 未提交范围：本轮修改 `app/playwright.review.config.ts`（保留旧浏览器用例并追加本轮）；新增 `test/test_review_20261130.py`、`app/src/pages/tool/Review20261130.test.tsx`、`app/e2e/review-20261130.spec.ts`、本报告；本进度追加摘要。原有未跟踪 `docs/reviews/` 两文件及 `docs/项目介绍/` 保留，没有修改。未更改生产业务实现、历史迁移和根 `.env`。
- 未覆盖：真实供应商、真实网络断连经代理全部时序、所有页面/权限/屏幕组合、外部存储宕机持久补偿、发布及会话全部并发矩阵；本轮没有重跑 GitHub CI 或部署。四项待验证疑点与新增能力建议在报告分开列出，均不混入确认缺陷。
- 结束只读核对：后端 ready，mysql/redis/minio/milvus 全 true；前端 HTTP200。本轮未重启或停止原有服务，没有新增真实 API 消耗和用户必须手改配置事项。

## 续审修复 A–F（2026-11-30）

### 独立复核Minor小修（2026-11-30）

- 修复新建工具Headers提交无来源的密钥占位符时ValueError泄漏为500：与更新路径统一返回业务码44006；API回归确认未创建数据库记录。
- RED：`test_review_final_boundaries.py::test_new_tool_placeholder_without_prior_secret_returns_business_validation_error` 原先为未处理ValueError/500；GREEN：该项及R01跨origin旧密钥回归 2 passed。最终后端 `python -m pytest -q --tb=short`：343 passed / 1 skipped / 4 deselected（195.83s）；Ruff及diff check通过。前端未改动。
- 已同步更新续审交付记录和现有PR说明；此项不需要数据库迁移、服务重启或用户手动处理。

用户授权按 A→F 修复并逐组提交，最终推送现有工作分支/PR并跟进CI，不自行合并。执行计划与契约见 `docs/reviews/2026-11-30-续审修复交付.md`。继续保留原报告和原作品集文档，测试严格 zhilian_test/Redis15，模型全部mock，不操作开发库。

- A / R01 已完成：规范化origin后决定Header占位符保留，跨源清除旧密钥、新值重新加密，前端提示同源规则。移除R01 xfail。后端253passed/1skipped/4deselected/13xfail，Ruff/diff通过；前端tsc/lint/format、56passed/1expectedfail/build通过；Chromium14passed。剩余标记均属于后续组，提交见Git历史“续审修复 A”。起始误重叠的测试结果已明确废弃，最终数据库验收串行通过。
- B / R02 R03 R09 R13 已完成：历史正序/工具函数名与绑定启用边界/function_call别名规范/关闭与取消消息及SDK用量清理。后端264passed/1skipped/4deselected/9xfail，Ruff/diff通过；前端tsc/lint/format、56passed/1expectedfail/build，Chromium14passed。移除4个xfail，新增7项回归；正常done关闭保持success，禁用内置检索不能被隐式重新开放。提交见Git历史“续审修复 B”。
- C / R04 R07 R12 已完成：版本JSON保存模型选择和来源，默认模式与草稿隔离；旧模型事实未知明确标记并冻结变更前关联，无表结构迁移。父锁+版本当前读保证并发发布单调；旧重复标签用ID准确回滚，回滚前校验资源且失败原子保持。后端274passed/1skipped/4deselected/5xfail，Ruff/diff通过；前端tsc/lint/format、58passed/1expectedfail/build、Chromium14passed。移除3个标记（R07参数化2例），提交见“续审修复 C”。
- D / R05 R06已完成：共用租约/pending先提交/严格重建失败/共享当前读与Milvus Strong/延迟任务复查/续租失权取消/并发汇总锁序及当前计数。新增20项边界，最终后端296passed/1skipped/4deselected/3xfail（168.85s）；Ruff/diff通过；前端tsc/lint/format、58passed/1expectedfail/build，Chromium14passed；真实存储链路最终1passed/10.44s（全部模型mock，首次检索即见）。移除R05/R06标记，剩余3xfail属E。提交见Git历史“续审修复 D”。E/F待执行。用户补充：若实际确认远程embedding因欠费不可用，下载本地模型替代；本轮仍仅mock，未确认欠费。
- D提交`1e85b89`。E / R08 R10 R14已完成：身份编辑/真实币种与每千报价/分币种统计会话导出预算告警/历史配置dry-run及CAS回滚；新增revision e106c8d92a41仅在测试库实际升级降级再升级，开发库未改。最终后端327passed/1skipped/4deselected（179.30s，无xfail），追加SDK账单闭环/计划拒绝/精度/迁移复跑4passed；Ruff/diff，前端69passed/1expectedfail及tsc/lint/format/build，Chromium14passed。移除R08/R10/R14标记；剩余前端R11待F。迁移及历史人工币种确认说明见本轮交付，需要用户在维护时备份后正常upgrade head；本轮未操作开发库。
- E提交`6a1bd83`。F / R11本地验收完成：路由代际+同步请求令牌隔离success/error/finally，保留旧GET隔离/重试/复杂字段/重复提交/A安全提示。新增复现6failed/4passed→工具19passed；前端全量77passed，无expectedfail，tsc/lint/format/build通过，Chromium16passed；后端330passed/1skipped/4deselected（180.21s，无xfail），Ruff/diff通过；真实存储最终1passed/10.35s。提交后继续整支独立复核、push现有工作分支/PR#1及CI，尚不声明远端收尾完成。
- F提交`9760fee`。独立整支复核5项Important已补修：HTTPX IDNA、未配对工具历史及首帧关闭、回滚/删除当前事实、UNKNOWN不完整原始账单保留；另验证修正旧RR向量维度配置，关闭回收已启动工具。新增12项边界通过，最终全量复跑进行中；延期Minor（无旧值占位符新建时报错码未统一）及验证边界在交付中明确记录，尚未push。
- 最终复核补修验收：后端342passed/1skipped/4deselected（181.60s，无xfail），真实存储最终1passed/10.62s；前端tsc/lint/format、77passed/build、Chromium16passed，Ruff/diff通过。索引约束回归曾1failed，保留原断言修正UTC过滤后全量通过。现仅余原有未跟踪课程文档/项目介绍（保留），将推送当前工作分支、更新PR#1并跟进最新CI；开发库迁移/历史币种确认事项在“需要用户处理”及交付中说明。
- 远端收尾：业务补修`9c826bd`已push到`origin/codex/all-tasks`，PR#1说明已更新且保持open未合并。该代码提交CI run46312775233后端/前端均success，E2E run46312775231 success；下载日志确认后端341passed/2skipped/4deselected、前端77passed、托管E2E17passed无flaky。CI后端无MinIO故原上传测试skip（另显式存储专项默认skip），本机342passed且真实存储另1passed的差异已解释。文档收尾提交后继续确认PR最新检查；所有本轮改动已提交，原有课程文档与项目介绍未跟踪保持原样。没有新增真实模型消耗或更改根.env。

## 任务 11–14（2026-12-10）

基线：`codex/all-tasks` / `1ba99a3`，工作分支 `codex/resume-upgrade`。严格顺序验收并逐项提交，最后推送与跟进 PR CI。保留旧未跟踪文档、项目介绍与 logs。

| 任务 | 状态 | 提交 | 验收 |
|---|---|---|---|
| 11 提示词变量替换 | 已完成 | `8529072` | 356 passed / 1 skipped / 4 deselected；前端 78 tests、tsc/lint/format/build 通过；Chromium API 模拟 1 passed；测试库变量迁移升降级通过。见 delivery/11.md |
| 12 工具接入扩展 | 已完成 | `418e624` | 405 passed / 1 skipped / 4 deselected；前端80 tests与tsc/lint/format/build，Chromium3 passed；测试库新迁移升降级、真实SQL与SDK闭环通过。独立审查未返回有效结果，见delivery/12.md |
| 13 压测与效率实测 | 已完成 | `6b251b9` | 414 passed / 1 skipped / 4 deselected；前端80 tests、tsc/lint/format/build通过。29阶段9079请求保留；4worker纯对话200路682/682、P95首内容1214ms达标；1worker工具10路33/33、P95 1769ms。人工计时留空。见delivery/13.md |
| 14 作品集整理 | 已完成，已推送草稿PR且CI通过 | `8a5beca` | 后端415passed/1skipped/4deselected；前端80tests与tsc/lint/format/build通过；API模拟3passed，隔离Docker主流程1passed。历史风险用户接受；最终push前等用户手动清理.env并确认。见delivery/14.md |

执行取舍：遵循附件直接连续执行；在当前检出切工作分支，避免复制任何 `.env`。测试启动器显式禁用 dotenv 源，凭据仅使用 Compose 内的合成默认值。


### 任务14：历史凭据风险决定（2026-12-10，用户时区）

- gitleaks未安装，按附件允许的fallback使用git log --all -p和常见密钥正则，覆盖51个可达提交；只输出命中文件、提交、规则，未读取任何dotenv内容。
- `a263aced862c03d0fc5567476ea3c4c661196b67:test/test_file_uploader.py`：历史MinIO SDK直接使用非占位符access/secret凭据；`dd5a190a36135b3b127f7d26b8740d7ef47d28a2:src/utils/jwt_utils.py`：旧固定JWT签名密钥。历史HTTP请求另有Bearer令牌。当前有效性未验证，未连接/重放这些凭据。
- 2026-12-10发现历史认证凭据后按附件立即暂停task14；2026-12-10用户决定“接受保留风险”，允许继续整理，不要求轮换凭据，不改写Git历史。
- 用户将在所有项目工作结束后手动删除 `.env` 敏感值。助手不得读取或修改 `.env`，因此最终push前提醒用户并等待确认。
- 接受风险不表示凭据已被验证为失效；未连接、重放或验证这些凭据。不要在文档、截图或命令输出中复述密钥。
- 元数据检查未见.env路径进入历史；`.cache/` 已忽略。任务14计划补充 `logs/` 忽略规则并复核。完整卫生与展示验收未完成，不能声称作品集完成。
- task11 `8529072`、task12 `418e624`、task13 `6b251b9`已完成并提交；当前安全停止记录及task14扫描脚本/报告未提交。保留原有历史文档链接修改、旧未跟踪文档/项目介绍/logs，未擅自覆盖。

### 任务14本地交付（2026-12-10）

- 中英文README更新能力、架构、版本变量/统一工具/HTTP与DB安全/RRF/租约及源码链接；仅引用任务13实测值。保留课程来源与LICENSE，按本地学习基线83292c8及任务提交区分工作，加入过程记录、GitHub徽章、About/topics和简历草稿。
- 专属 `docker/docker-compose.demo.yaml`：7个cg-portfolio容器/独立卷，zhilian_test/Redis15、假模型，仅本机8089。显式空env文件与SETTINGS_ENV_FILE=none，不接触.env。初次假模型种子仍校验公网域名而失败，新增离线DNS用例先复现后改为local供应商；不改真实模式验证规则。相关27项通过，最后完整415passed/1skipped/4deselected（191.26s）。
- 前端80passed（25.56s），tsc/lint/format/build通过。Docker演示7服务healthy、seed_e2e成功；真实MinIO/Milvus主流程1passed（14.7s），含检索实际结果/流式回答/对话正文/费用图；API模拟3passed。9张截图均目视检查。
- 51个可达提交历史启发式扫描记录8个唯一命中（含明确合成值）；用户接受保留风险，无轮换、验证、重放或历史重写。dotenv仅路径元数据检查，未见.env入历史；.env.example敏感项为占位符或空；.env/.cache/logs忽略，已跟踪.env/log/cache为0。
- 已跟踪文本路径审计只余通用Windows文件名安全测试；泛化协作/任务/审查中的本机路径，将示意邮箱改example.com。60个README相对目标缺失0，Ruff/diff通过。原有两份历史文档修改及未跟踪旧文档/项目介绍保留，不纳入本轮提交。
- 最终push、草稿PR和CI尚未执行；按用户要求等其手动清理.env敏感值并确认。人工效率计时/真实模型/生产容量未验证，不编造结果。

- 独立审查代理两次只返回规则确认，未产生有效审查结果；不记为通过。主代理已自审diff与全部任务验收。独立演示7容器及网络已收回，数据卷保留，原cg-upgrade中间件继续运行。


### 2026-12-11 复检与远端收尾授权

- 用户明确指示“不改 .env，取消这个前置条件，继续 push”。此前等待手动清理的条件已取消；保留本地配置，不读取、修改或提交 `.env`。历史凭据保留风险的既有决定不变。
- `8a5beca` 复检：后端415 passed / 1 skipped / 4 deselected（220.58s）；前端22 files / 80 tests，tsc/lint/format/build通过；Chromium API模拟3 passed（12.0s）；Ruff/diff与60个README本地相对链接检查通过。未重跑完整Docker演示或压测。
- GitHub API确认PR #1为open、未合并；本轮草稿PR目标为`codex/all-tasks`，工作分支`codex/resume-upgrade`。当前开始推送并跟进本轮CI，结果另行补录。


### 2026-12-11 首轮 CI 与测试初始化修复

- 已推送`codex/resume-upgrade`并创建草稿PR #2：https://github.com/yushengio/zhilian-agent-platform/pull/2，目标`codex/all-tasks`；未合并。
- 首轮CI run48739742399：前端80项通过；后端410 passed / 2 skipped / 4 deselected / 1 failed / 3 errors。E2E run48739742492为20 passed（47.9s，无flaky）。
- 后端失败原因为全新检出缺少basetemp父目录，以及create_all先建表却无Alembic版本记录，导致新变量迁移测试重复建users表。仅修改`test/conftest.py`：pytest配置时创建临时目录父级；测试库创建后先实际执行Alembic upgrade head，再补齐metadata表。未修改业务代码或历史迁移，也未用stamp跳过DDL。
- 在本地仅重建`zhilian_test`，以全新空库和原先不存在的临时目录复跑完整验收：415 passed / 1 skipped / 4 deselected（211.73s）；Ruff与git diff --check通过。未触及开发库或真实模型。新一轮远端CI仍需实际确认。


- 第二轮CI run48741655854消除了临时目录和迁移错误，但压测准备测试因默认pytest入口尚未禁用dotenv而被隔离断言拒绝：413 passed / 2 skipped / 4 deselected / 1 failed。前端80项及E2E run48741655886的20项（45.1s，无flaky）通过。
- 补齐`test/conftest.py`在导入Settings前设置`SETTINGS_ENV_FILE=none`，保留压测隔离断言。使用未预设该变量的进程直接运行`python -m pytest -q`全量，415 passed / 1 skipped / 4 deselected（196.11s），Ruff/diff通过。测试凭据只使用隔离Compose合成值，未读取dotenv；待新提交远端复验。


### 2026-12-11 远端交付验收

- 工作分支已推送：`codex/resume-upgrade`；草稿[PR #2](https://github.com/yushengio/zhilian-agent-platform/pull/2)目标为`codex/all-tasks`，保持open、draft且未合并。用户明确取消清理`.env`前置条件；没有读取、修改或提交`.env`，没有强推或推送main。
- 最新业务/测试配置提交`40d60a5`：[CI run48743238877](https://github.com/yushengio/zhilian-agent-platform/actions/runs/48743238877)后端与前端均success；[E2E run48743238835](https://github.com/yushengio/zhilian-agent-platform/actions/runs/48743238835) success。
- 下载原始日志确认：后端414 passed / 2 skipped / 4 deselected（179.68s），Ruff通过；前端22 files / 80 tests，类型、lint、format、build通过；E2E20 passed（43.6s，无flaky）。CI后端未运行MinIO，上传测试跳过；本地具备MinIO时415 passed / 1 skipped / 4 deselected，两者差异来自环境覆盖。
- 本地补修验证包含空测试库实际迁移与不存在的临时目录（415 passed，211.73s），以及不依赖包装器的直接pytest入口（415 passed，196.11s）；模型全mock、仅zhilian_test/Redis15。
- 本轮修复只在测试初始化：创建basetemp父目录、空库先真实Alembic升级、默认禁用dotenv。三处问题均保留首次远端失败证据，未关闭隔离断言或用stamp代替DDL。未修改历史迁移。
- 29个阶段9079条压测原始请求重新核对通过；没有重跑负载测试、完整本地Docker演示或真实模型。人工搭建耗时、真实模型及生产容量仍未验证，历史凭据风险仍按用户决定保留。
- 此后的交付记录同步仅修改文档；提交后继续核对PR最新SHA的三项检查。原有两份用户文档改动与未跟踪内容保持原样。


## 任务15：项目更名（2026-12-11）

- 用户确认中文“智链”、英文`zhilian`。源码、注释、文档、前端包名、Compose/CI和新测试库同步更名；真实dotenv、Git历史、原始测量数据和开发数据保持。
- 全量后端415 passed / 1 skipped / 4 deselected；前端80 tests与tsc/lint/format/build；Chromium API模拟3 passed、真实隔离演示主流程1 passed；Ruff和README60链接通过。
- 重生成8张界面截图，项目介绍Word更名并更新内嵌截图，最终9页逐页检查。演示容器/网络已清理，卷保留。
- 根目录改名被Claude项目会话的Windows目录锁阻止，等待用户完全退出Claude后重试；新路径核查尚未执行。详细边界和失败修正见delivery/15.md。本轮未提交或推送。

- Claude已由用户退出，剩余Codex文件监视占用。准备限时后台更名，等待用户退出Codex释放后执行；结果见新目录`.cache/directory-rename-result.json`，尚不能声明目录完成。


## 任务16：更名收尾（2026-12-12）

- 已确认目录更名完成，真实备份文件名保持原样；本轮校正文档引用及中英文测试入口。
- PID49004为优酷播放器，不是项目后端，未结束。固定pytest-temp由另一Windows沙箱账户持有0700等效ACL，修复前全量已复现3项ERROR，实际结果为412 passed / 1 skipped / 4 deselected / 3 errors（202.04s）。
- 使用独立临时目录和仅本次清理，保留断言退出码；准备连续两次完整后端及全部前端验收。验收后分更名、收尾两次提交，普通push并保持PR #2草稿及目标分支。

- 任务16本地最终：完整后端连续两次417 passed / 1 skipped / 4 deselected，0 error（202.65s、195.11s）；本次临时目录均清理完毕。前端80项及tsc/lint/format/build、Ruff/diff、README60链接通过。仅保留旧pytest结果缓存跨账户写入告警，不影响断言；详见delivery/16.md。用户确认保留现有Git作者，不追加额外署名。

- 任务15提交`a9f157a`（109文件）；任务16本地验收通过，准备独立提交和远端收尾。


### 任务15–16远端交付（2026-12-12）

- 项目目录已确认为zhilian-agent-platform，任务15提交`a9f157a`（109文件）；任务16提交`446f2ed`（12文件），均已普通push。
- 草稿PR #2保持目标codex/all-tasks、open且未合并，标题/说明已补充更名和测试清理。
- `446f2ed` CI run48825386318后端/前端success，实际日志416 passed / 2 skipped / 4 deselected（190.42s）、前端80项、Ruff/类型/lint/format/build通过；E2E run48825386295为20 passed（44.5s，无flaky）。CI后端无MinIO，上传项额外skip，已解释与本地417项差异。
- 两次本地全量417项、0 error和临时目录清理已验；PID49004是优酷，未操作。用户未跟踪文档/项目介绍/logs未纳入，dotenv、开发服务、开发库、历史迁移和Git历史保持。详细证据及用户手动事项见delivery/16.md。
- 本次记录同步为文档提交，仍需确认最新PR检查，不自行合并。
