# 补充审查修复与部署验收

用户于 2026-11-29 授权先修复补审发现的问题，再完成 GitHub CI、本机隔离部署和空白 Linux 环境验收。

## 执行清单

- [x] 修复混合 Agent 配置迁移和空供应商 Key，验证两次迁移幂等。
- [x] 修复 SSE 跨块换行，验证中文逐字节流、CRLF、终止标记。
- [x] 修复跨日效果评估、导出筛选、页面筛选与工作台告警入口。
- [x] 统一告警预览和后台规则，补规则编辑、范围、冷却时间和事件分页。
- [x] 后端全量与前端检查通过后提交，推送工作分支并创建 PR，跟进 CI。
- [x] 使用独立 cg-verify 容器、网络、数据卷、端口和合成配置验收生产 Compose。
- [x] 检查可用 Linux 虚拟化能力，在空白 Linux 环境验证一键启动，记录实际覆盖范围。

在现有 codex/all-tasks 分支继续工作。测试库统一使用 chenguang_test 和 Redis 15，数据库测试顺序运行。根 .env 保持禁止访问。部署验收的配置使用独立合成凭据，验收容器内数据库也使用 chenguang_test。不发真实模型或向量请求。

## 验收结果

- 后端最终全量 222 passed / 4 deselected（56.45s），Ruff 全量通过。测试缓存目录写入权限警告未影响断言。
- 前端 tsc、lint、format:check 均通过，Vitest 13 files / 39 tests；构建通过。已有 jsdom navigation 提示、Browserslist 数据和 Rollup 注释提示。
- Chromium 原有审查用例 4 passed。独立生产 Compose 经 nginx 登录，10 个系统管理/统计页面加载正常，实际创建、编辑、测试规则，无未捕获浏览器异常。
- Windows 隔离部署最初因入口脚本 CRLF 导致启动失败，新增 .gitattributes 约束 Shell LF 后重试，7/7 healthy，管理员新建 62 权限、2 角色。验收使用 cg-verify、独立数据卷、chenguang_test / Redis 15、18088 端口及合成配置。
- 初始化脚本增加独立配置、项目名和跳过演示参数。Compose 增加容器前缀、配置路径、数据库与 Redis 库参数，默认部署方式保持原有入口。修复 Windows PowerShell 5.1 不支持 Path.GetRelativePath 的兼容问题。
- 当前运行时把 chat 用量绑定到确切助手消息，成功、失败、取消均覆盖，修复同会话并发模型筛选错位。
- 评估消息按消息创建日统计，标注和标签继续按会话创建日统计。历史缺少确切助手关联且模型同名的记录无法唯一重建，按已有模型名兼容，当前新记录使用确切关联。
- 文档告警 Agent 范围按其当前关联知识库解释，无关联时返回零样本。SSE 保留旧版本对 EOF 未留空行尾帧的兼容。

## 真实 CI 与冷启动结果

- PR 为 [#1](https://github.com/yushengio/chenguang-agent-platform/pull/1)，工作分支 codex/all-tasks，main 未合并。
- 首次真实 CI 暴露 app/src/lib/schemas.ts 和其测试被通用 lib/ 规则忽略，已补提交并修正忽略规则。冷启动也暴露旧 MinIO 镜像无法匿名拉取，使用 [Milvus 官方采用的镜像](https://github.com/milvus-io/milvus/pull/53889)，版本为 RELEASE.2024-12-18T13-15-44Z，固定 OCI 摘要 1dce27c494a16bae114774f1cec295493f3613142713130c2d22dd5696be6ad3。应用和 Milvus 数据读写已通过实际验收，未对开发数据卷执行版本切换。
- 最终代码提交 0145cf5 的 [GitHub CI](https://github.com/yushengio/chenguang-agent-platform/actions/runs/46278001841) 后端和前端成功，[E2E](https://github.com/yushengio/chenguang-agent-platform/actions/runs/46278001842) 输出 5 passed（39.2s），无 flaky。此前 E2E 有 1 flaky / 4 passed，测试按“最后一个按钮”定位时会抢在删除权限加载前点中模型测试按钮。增加按钮名称并明确等待后，本地重复 3 次共 12 passed，远端首次通过。
- Windows PowerShell 5.1 再跑初始化成功，新增权限/角色为 0，管理员已存在，输出正确隔离地址 http://localhost:18088。为兼容 Windows 默认脚本解码，init.ps1 使用 UTF-8 BOM。
- 创建专用 WSL2 发行版 cg-verify-linux，其文件系统来自 docker:27-dind，仅带 Docker 工具，初始实查 0 容器、0 镜像、0 数据卷，使用其自身 dockerd，未共享 Docker Desktop socket。该环境不是外部物理服务器。
- Linux 执行 CG_CONFIG_FILE=/root/chenguang/.cache/verify.env CG_PROJECT_NAME=cg-linux-verify CG_SKIP_DEMO=true sh scripts/init.sh，从网络拉取依赖并首次构建，最终 7/7 healthy。后端 /health/ready 返回 ready，mysql/redis/minio/milvus 全 true；首页正常，nginx /docs 为 404。再次 seed_admin 新建 0 权限/0 角色。
- Linux 地址 http://localhost:18089 经 Chromium 实际登录，7 个系统管理页面及 3 个统计页面加载正常，规则创建、编辑、测试完成，无 pageerror。

独立启动使用 scripts/init.ps1 的 -EnvFile、-ProjectName、-SkipDemo 参数，Linux 对应 CG_CONFIG_FILE、CG_PROJECT_NAME、CG_SKIP_DEMO。配置中设置 CG_CONTAINER_PREFIX、FRONTEND_PORT、DB_NAME、REDIS_DB 以隔离服务和数据。外部服务器上的 DNS、证书、域名访问未包含在这次本地 Linux 验收内。

验收后已清理本轮 cg-verify 容器/数据卷和临时 cg-verify-linux WSL2 发行版。开发前端 5173 返回 200，后端重启加载修复后 /health/ready 为 ready，四个依赖全部 true。工作期间出现的 docs/reviews/ 为未纳入本次提交的工作区文档。
