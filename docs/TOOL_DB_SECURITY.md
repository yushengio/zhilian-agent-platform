# 数据库工具安全模型

`db_query` 只执行管理员保存的 MySQL SELECT 模板。模型只提供命名参数值；参数通过 SQLAlchemy/asyncmy 绑定，不做字符串替换。保存和执行都使用 SQLGlot 的 MySQL AST：只接受单条 SELECT/UNION（包括 WITH SELECT），拒绝写入、INTO OUTFILE/DUMPFILE、锁、会话变量、注释、优化提示、跨库限定表名及非白名单函数。SLEEP、BENCHMARK、LOAD_FILE 和自定义/存储函数均拒绝。SQL 重新从已验证 AST 生成，不直接执行原输入。

每次查询使用独立 NullPool 短连接，与平台主连接池分开。执行 `START TRANSACTION READ ONLY`，设置会话 `MAX_EXECUTION_TIME`，另有客户端总体超时；完成或失败均回滚并释放连接。服务端外层查询限制为 max_rows+1（默认100，上限1000），只返回 max_rows 并标记 truncated。外层子查询要求输出列名唯一；重复列请预设别名。Decimal 转字符串，日期/时间转 ISO，bytes 转带 base64 字段的对象。结果还会经过统一工具字符截断和调用日志。

数据源管理有独立的 `datasource:read/create/update/delete/test` 权限。密码使用现有 Fernet 配置加密，响应仅返回 `******` 或空串；不得从接口读取明文。相同连接身份（规范主机、端口、库、用户名）可用 `******` 保留；身份变化必须重填。删除数据源与新建/修改工具引用共用父行锁，被引用时拒绝删除。禁用数据源无法执行工具。

默认 `TOOL_DB_ALLOW_PRIVATE=false`，DNS 解析后拒绝私有、回环、链路本地、保留、组播和非公网地址；该设置与 HTTP 工具例外独立。保存和每次连接前都会校验。`true` 仅用于明确授权的隔离开发/测试目标，不能因此放宽 SQL 校验或只读事务。数据库名 `chenguang` 始终拒绝；与当前平台 DATABASE_URL 的 host:port+database 相同、或解析地址相交且端口/库相同的目标也拒绝。测试正例通过隔离的平台身份替身连接 `chenguang_test`，不操作开发库。

威胁与未完全防护项：DNS 检查到连接之间仍有重绑定竞争窗口；别名、代理端口、负载均衡、端口转发不能可靠证明数据库身份；只读查询仍可读取敏感数据或消耗大量 CPU/内存/扫描量，返回行数不代表扫描成本。不要把平台或有写权限的账号作为数据源。生产使用专门只读账号，只给所需表/视图的 SELECT，撤销 FILE、EXECUTE、管理权限；通过网络出口策略、数据库防火墙和查询资源配额兜底。当前连接没有可配置的 MySQL TLS 信任策略，跨不可信网络应使用受控安全隧道或部署网络层 TLS 策略后再接入。

模型不能提交 SQL、主机、密码或数据源 ID；工具参数 schema 应声明业务参数并关闭 additionalProperties。管理员定义 SQL 的权限仍然要求受信任的工具编辑者。本轮没有在开发库部署迁移或连接真实业务数据源。
