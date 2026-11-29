# 补充审查修复与部署验收

用户于 2026-11-29 授权先修复补审发现的问题，再完成 GitHub CI、本机隔离部署和空白 Linux 环境验收。

## 执行清单

- [x] 修复混合 Agent 配置迁移和空供应商 Key，验证两次迁移幂等。
- [x] 修复 SSE 跨块换行，验证中文逐字节流、CRLF、终止标记。
- [x] 修复跨日效果评估、导出筛选、页面筛选与工作台告警入口。
- [x] 统一告警预览和后台规则，补规则编辑、范围、冷却时间和事件分页。
- [ ] 后端全量与前端检查通过后提交，推送工作分支并创建 PR，跟进 CI。
- [ ] 使用独立 cg-verify 容器、网络、数据卷、端口和合成配置验收生产 Compose。
- [ ] 检查可用 Linux 虚拟化能力，在空白 Linux 环境验证一键启动，记录实际覆盖范围。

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

GitHub CI 和空白 Linux 部署继续执行中。
