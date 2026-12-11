# 任务 05：工具与 Agent 运行时

前置：任务 04 已完成（`llm_client`、`retrieve` 可用）。通用约定见 [README](README.md)。

## 1. 背景与目标

Agent 目前只是一条配置记录。"启动"和"停止"只改状态字段，Agent 测试页（`app/src/pages/agent/Test.tsx`）是写死的假回复，工具测试接口永远返回"测试成功"。

本任务让 Agent 真正运行起来。完成后应满足：

1. 工具可以真正执行：用户配置的 HTTP 工具和平台内置工具。
2. Agent 根据配置完成一次完整对话：加载历史 → 检索知识库 → 组装提示词 → 调用模型 → 执行工具调用（可多轮）→ 流式返回。
3. 每次对话的消息、检索结果、工具调用、各步骤耗时和用量都持久化，供任务 06 的对话日志使用。
4. Agent 测试页可以真实对话，并展示调试信息（推理链路、知识检索、工具调用、原始响应）。
5. HTTP 工具调用有基本的安全防护，不能被用来访问内网。

## 2. 工具

### 2.1 工具类型统一

现状：前端创建工具时 `type` 可选 `api`、`function`、`database`；后端模型注释写的是 `builtin`、`http_api`、`custom_function`；`tools.type` 没有任何校验。

统一为：

| 类型 | 含义 | 本任务是否实现执行 |
|---|---|---|
| `http_api` | 调用用户配置的 HTTP 接口 | 是 |
| `builtin` | 平台内置的 Python 函数 | 是 |

- 后端 `ToolCreate.type` 改为 `Literal["http_api", "builtin"]`。
- `builtin` 类型的工具由系统预置（见 2.4），用户不能通过接口创建；创建接口传入 `builtin` 时返回业务错误。内置工具不能删除、不能修改 `config` 和 `function_definition`，只能启用、禁用和修改描述。
- 前端 `app/src/pages/tool/Create.tsx` 的类型选项改为只有 `HTTP API`（值为 `http_api`），去掉"自定义函数"和"数据库"。工具列表和详情页对 `builtin` 显示"内置"标签。
- 迁移：库中已有的 `api` 类型改为 `http_api`；`function`、`database` 类型的工具改为禁用并在描述前加"[已不支持]"。

### 2.2 工具定义校验

- `function_definition` 必须符合 OpenAI 工具格式：`name`（只允许字母、数字、下划线、连字符，长度 1 到 64，全局唯一）、`description`（必填）、`parameters`（JSON Schema 对象，`type` 必须为 `object`）。
- 用 `jsonschema` 库校验 `parameters` 本身是合法的 JSON Schema（Draft 2020-12），加入依赖。
- 注意前端生成 `name` 的方式是把工具名转小写并把空格换成下划线，中文工具名会生成中文的函数名，不符合要求。前端改为：增加一个"函数名"输入框，默认由工具名生成，用户可修改，提交前在前端按同样规则校验。

### 2.3 HTTP 工具执行器

`config` 结构（与前端一致，补充两个字段）：

```json
{
  "method": "GET",
  "url": "https://api.example.com/weather",
  "headers": {"X-Api-Key": "..."},
  "timeout": 10000,
  "body_template": null,
  "max_response_chars": 4000
}
```

- 参数传递：`GET` 和 `DELETE` 把模型给出的参数作为查询字符串；`POST`、`PUT`、`PATCH` 作为 JSON 请求体。`url` 中可以有 `{参数名}` 占位符，替换时对值做 URL 编码，被用于占位符的参数不再放入查询字符串或请求体。
- 执行前用工具的 `parameters` 校验模型给出的参数，不合法时不发送请求，把校验错误作为工具结果返回给模型（让模型自行修正），而不是抛异常中断对话。
- `timeout` 单位为毫秒，范围 1000 到 30000。
- 响应：只接受 2xx；内容为 JSON 时原样序列化，否则取文本；超过 `max_response_chars`（默认 4000，上限 20000）时截断并注明"[已截断]"。
- **安全（必须实现）**：
  - 只允许 `http` 和 `https`。
  - 发送前解析域名得到所有 IP，任何一个属于回环、私有、链路本地、保留、组播地址（`ipaddress` 模块的 `is_private`、`is_loopback`、`is_link_local`、`is_reserved`、`is_multicast`，以及 `169.254.169.254` 这类云元数据地址）时拒绝。
  - 不自动跟随重定向（`follow_redirects=False`），3xx 视为失败，防止通过重定向绕过上面的检查。
  - 限制响应体最大读取 1MB。
  - 新增配置 `TOOL_HTTP_ALLOW_PRIVATE`（默认 `false`），为 `true` 时跳过内网检查，仅用于本地开发调试内网服务，在 `.env.example` 中注明风险。
  - 在 `docs/` 下的设计说明中写明：DNS 解析与实际连接之间存在 DNS 重绑定的时间窗口，本实现未完全防护，生产环境应通过出口代理限制。
- `headers` 中的值在接口响应中脱敏：`GET /tools/{id}` 返回的 headers 只显示键名，值显示为 `******`。更新时值为 `******` 表示保持原值不变。headers 在库中用任务 02 的 `crypto_utils` 加密存储。

### 2.4 内置工具

新建 `src/modules/tool/builtins/`，每个内置工具是一个带 `name`、`description`、`parameters` 和 `async run(args, ctx)` 的类，通过注册表登记。`seed_admin.py` 运行时把注册表中的内置工具同步到 `tools` 表（幂等，存在则更新定义，默认状态 `enabled`）。

实现以下 3 个：

| 名称 | 作用 | 参数 |
|---|---|---|
| `get_current_time` | 返回指定时区的当前日期时间和星期 | `timezone`（可选，默认 `Asia/Shanghai`，IANA 名称） |
| `calculator` | 计算算术表达式 | `expression`（字符串） |
| `knowledge_search` | 在 Agent 绑定的知识库中检索 | `query`（字符串）、`top_k`（可选，默认 5，最大 10） |

- `calculator` **不得使用 `eval`**。用 `ast` 解析，只允许数字、`+ - * / // % **`、括号和一元正负号；幂运算的指数绝对值不超过 100，结果长度不超过 1000 字符。
- `knowledge_search` 调用任务 04 的 `retrieve`，知识库范围取自当前 Agent 的 `knowledge_base_ids`（通过 `ctx` 传入），Agent 没有绑定知识库时返回提示。返回内容附带来源文档名和分段序号。

### 2.5 工具测试接口

`POST /tools/{id}/test` 改为真实执行，请求 `{"input": {...}}`，返回 `{"success", "output", "error", "latency_ms"}`（结构不变）。

- 测试时同样做参数校验和安全检查。
- 禁用状态的工具也允许测试（方便调试后再启用）。
- `knowledge_search` 在测试时没有 Agent 上下文，要求 `input` 中额外提供 `knowledge_base_ids`。

### 2.6 工具统计

`tools.call_count_7d`、`success_rate`、`avg_latency` 当前是不会变化的静态列。新建表 `tool_call_logs` 记录每次调用（由 2.5 测试和 Agent 对话产生）：

| 列 | 说明 |
|---|---|
| `tool_id`、`tool_name` | 不加外键 |
| `source` | `tool_test`、`agent_debug`、`agent_api` |
| `agent_id`、`conversation_id`、`message_id` | 可空 |
| `arguments` | JSON，记录前对敏感参数无需处理（工具参数由模型生成） |
| `output` | Text，截断到 4000 字符 |
| `success`、`error_message`、`latency_ms` | |

工具列表和详情接口返回的三个统计值改为由该表按最近 7 天实时聚合（一条 `GROUP BY tool_id` 查询完成列表页所有工具的统计）。原来的三个列保留但不再写入，在模型中加注释说明。

## 3. 对话数据模型

新模块 `src/modules/conversation/`。

**`conversations`**：

| 列 | 说明 |
|---|---|
| `agent_id` | 外键 `agents.id`，`ON DELETE SET NULL`，可空 |
| `agent_name` | 冗余存储，Agent 删除后日志仍可读 |
| `agent_version` | 对话开始时 Agent 的版本号 |
| `user_id` | 外键 `users.id`，`ON DELETE SET NULL`，可空 |
| `source` | `debug`（测试页）或 `api`（任务 07 的开放接口） |
| `title` | 取第一条用户消息的前 50 个字符 |
| `status` | `active`、`completed`、`error` |
| `message_count`、`total_tokens` | 冗余计数 |
| `total_cost` | Numeric(14,6) |
| `last_message_at` | |
| `satisfaction` | 可空，`positive` 或 `negative`（任务 06 写入） |
| `tags` | JSON 列表，默认空（任务 06 写入） |

索引：`(agent_id, created_at)`、`(user_id, created_at)`、`last_message_at`。

**`messages`**：

| 列 | 说明 |
|---|---|
| `conversation_id` | 外键，`ON DELETE CASCADE` |
| `role` | `user`、`assistant`、`tool` |
| `content` | Text |
| `reasoning_content` | Text，可空 |
| `tool_calls` | JSON，可空，assistant 消息发起的工具调用（OpenAI 格式） |
| `tool_call_id` | 可空，tool 消息对应的调用 ID |
| `model_name` | 可空 |
| `prompt_tokens`、`completion_tokens`、`latency_ms`、`first_token_ms` | assistant 消息填写，多轮工具调用时为所有模型调用之和 |
| `cost` | Numeric(14,6) |
| `status` | `success`、`error`、`cancelled` |
| `error_message` | 可空 |
| `feedback`、`feedback_comment` | 可空（任务 06 写入） |
| `trace` | JSON，可空，assistant 消息的执行步骤（见 4.3） |

## 4. Agent 运行时

### 4.1 接口

`POST /api/v1/agents/{agent_id}/chat`，权限 `agent:debug`（加到权限常量），SSE 响应。

请求：

```json
{
  "message": "退货政策是什么？",
  "conversation_id": null,
  "use_draft": true
}
```

- `use_draft=true`（测试页默认）：使用 Agent 当前编辑中的 config。`false`：使用最近一次发布的版本快照（`is_current=true` 的版本），没有发布过时返回业务错误。
- 测试页的调试对话不要求 Agent 处于 `active` 状态。`active` 状态的含义是"可以通过开放接口调用"（任务 07），在 Agent 详情页的状态说明中写明。
- `conversation_id` 必须属于当前用户且属于该 Agent，否则返回业务错误。
- 消息长度 1 到 4000 字符。

### 4.2 执行流程 `src/modules/agent/runtime.py`

1. 校验阶段（在接口函数内、生成器开始前完成，失败返回普通 JSON 错误）：加载 Agent 和 config，`resolve_target(model_id)`。Agent 的 `model_id` 为空时使用默认模型（`models.is_default=true`），仍为空时报错。
2. 创建或加载会话，写入 user 消息，提交（用独立会话，原因见任务 03 第 2.6 节）。
3. 加载历史：最近 `max_turns` 轮的 user、assistant、tool 消息，按 OpenAI 格式还原（assistant 消息带 `tool_calls`，tool 消息带 `tool_call_id`）。不能拆散一组工具调用和对应的工具结果。
4. 检索：`rag_enabled` 且绑定了知识库时，用当前用户消息调用 `retrieve`（`count_hits=True`），参数取自 config。
5. 组装消息：
   - system：`system_prompt`。有检索结果时，在其后追加"参考资料"段落，每条带编号、来源文档名和内容，并附加指令：只依据参考资料回答，资料不足时明确说明不知道，引用时标注编号，如 [1]。
   - 历史消息 + 当前用户消息。
   - 估算总 token（任务 04 的 `count_tokens`），超过模型 `context_length` 的 80% 时从最早的历史开始丢弃，丢弃整组消息。
6. 调用模型（流式）。`tools_enabled` 时传入 `tool_ids` 中**已启用**的工具定义，以及在 RAG 开启时额外加入 `knowledge_search`。
7. 工具循环：模型返回工具调用时，并发执行本轮所有工具调用（每个工具有自己的超时），把结果作为 tool 消息追加后再次调用模型。最多 5 轮，超过后不再传入工具并要求模型直接回答。同一工具同参数在一次对话中重复调用 3 次以上时，直接返回提示让模型停止。
8. 整体超时为 config 的 `timeout` 秒，超时后终止并返回错误。
9. 持久化：assistant 消息（包括中间轮次的 assistant 工具调用消息和 tool 消息）、`trace`、用量汇总；更新会话的计数和 `last_message_at`。
10. 每次模型调用都通过 `llm_client` 记录用量，`source=agent_debug`，带上 `agent_id`、`conversation_id`、`message_id`。
11. 客户端中途断开：已生成的内容照常保存，assistant 消息 `status=cancelled`。
12. Agent 的 `call_count_7d` 和 `success_rate` 同样改为由 `messages` 表按最近 7 天实时聚合，不再使用静态列。

### 4.3 SSE 事件

使用具名事件（`event:` 行），方便前端区分。每个事件的 `data` 为 JSON：

| 事件 | 时机 | data |
|---|---|---|
| `conversation` | 开始 | `{conversation_id, message_id}` |
| `retrieval` | 检索完成 | `{latency_ms, chunks: [{segment_id, document_name, position, score, content(前 200 字)}]}` |
| `reasoning` | 推理内容片段 | `{delta}` |
| `token` | 回答内容片段 | `{delta}` |
| `tool_call` | 模型发起调用 | `{id, name, arguments}` |
| `tool_result` | 工具执行完成 | `{id, name, success, output(前 1000 字), latency_ms}` |
| `usage` | 每次模型调用结束 | `{round, model, prompt_tokens, completion_tokens, latency_ms, first_token_ms}` |
| `done` | 结束 | `{message_id, total_tokens, cost, latency_ms, status}` |
| `error` | 出错 | `{message}`，之后仍发送 `done` |

`trace` 字段保存的就是除 `token`、`reasoning` 以外的事件序列（附带时间戳），任务 06 的对话详情页按它展示执行链路。

同时扩展任务 03 的 `app/src/services/api/sse.ts`，支持解析具名事件。

### 4.4 前端：Agent 测试页

重写 `app/src/pages/agent/Test.tsx`，保留现有布局（左侧对话、右侧调试面板四个标签页）：

- 从路由参数读取 Agent ID，加载 Agent 信息，显示名称、模型、欢迎语和推荐问题（点击后直接发送）。
- 顶部切换"草稿配置"和"已发布版本"（对应 `use_draft`）。
- 流式显示回答，支持 Markdown 渲染（加入 `react-markdown` 和 `remark-gfm`），代码块可复制；引用编号 [1] 悬停时显示对应资料片段。
- 调试面板：
  - 推理链路：按 `trace` 显示步骤和耗时，包括推理内容。
  - 知识检索：`retrieval` 事件的结果。
  - 工具调用：每次调用的参数、结果、成功与否、耗时。
  - 原始响应：本轮所有 SSE 事件的 JSON。
- 删除现有的 Temperature、Top K、Model 下拉框（它们没有接线，且应在编辑页修改）。
- 显示本轮 token 用量、费用和耗时。
- 支持"新对话"和"停止"，401 处理同任务 03。
- 在 Agent 详情页（`Detail.tsx`）增加"测试对话"按钮，跳转到 `/agents/:id/test`（目前没有任何入口能进入测试页）。
- `Monitor.tsx` 为写死的数字，本任务不处理，任务 06 统一处理。

## 5. 演示数据

扩展 `scripts/seed_demo.py`，幂等：

- Agent "平台助手"：使用 `deepseek-chat`，绑定任务 04 创建的"智链平台使用手册"知识库，启用 RAG，启用工具并绑定 `get_current_time` 和 `calculator`，配置欢迎语和 3 个推荐问题，发布一个版本。
- 一个演示用的 HTTP 工具，调用一个公开、免费、无需 Key 的接口（自行选择，在交付说明中写明，并确认该接口当前可用），默认禁用。

## 6. 测试

- 使用任务 03 的模拟 LLM 接口，能按测试脚本依次返回：普通回答、工具调用、工具结果后的最终回答。
- 使用任务 04 的 `FakeMilvus` 和假向量化客户端。
- HTTP 工具用 `respx` 模拟目标接口。

用例：

1. 工具定义校验：非法 `name`、`parameters.type` 不是 object、非法 JSON Schema 均被拒绝；`name` 重复被拒绝；不能创建 `builtin` 类型。
2. HTTP 工具：GET 和 POST 参数传递正确；URL 占位符被替换并编码；参数校验失败时不发请求；响应截断；3xx 视为失败。
3. 内网防护：`http://127.0.0.1`、`http://localhost`、`http://10.0.0.1`、`http://169.254.169.254`、解析到私有地址的域名（mock DNS 解析）、`file://` 全部被拒绝；`TOOL_HTTP_ALLOW_PRIVATE=true` 时内网地址放行。
4. `calculator`：正常运算；`__import__('os')`、属性访问、函数调用、超大指数全部被拒绝。
5. headers 在响应中脱敏，库中为密文，更新时 `******` 保持原值。
6. Agent 对话：无 RAG 无工具时直接回答；开启 RAG 时 system 消息中包含参考资料；一轮工具调用后得到最终回答；多次工具调用后在第 5 轮强制结束；同参数重复调用被拦截；工具执行出错时模型收到错误信息而对话不中断。
7. 历史还原：第二次对话的请求中包含上一轮的 user、assistant、tool 消息且顺序正确；超过 `max_turns` 时最早的被丢弃；超出上下文长度时整组丢弃。
8. 持久化：消息、`trace`、用量正确；客户端断开时 assistant 消息为 `cancelled`；`use_draft=false` 时使用发布版本的配置。
9. 权限：别人的 `conversation_id` 被拒绝；无 `agent:debug` 权限返回 403。
10. SSE 事件序列与第 4.3 节一致（事件名称、字段）。
11. 工具和 Agent 的 7 天统计由日志实时计算正确。

live 测试（默认跳过）：用真实 DeepSeek 对"平台助手"问一个需要调用 `get_current_time` 的问题（如"今天星期几"），`max_tokens=100`，断言发生了工具调用且最终回答非空。

## 7. 不在本任务范围内

- 不做 MCP。
- 不做多 Agent 协作和工作流编排（`workflow` 类型的 Agent 按普通对话处理）。
- 不做对话日志页面（任务 06）、不做开放 API（任务 07）。

## 8. 验收

| # | 操作 | 期望 |
|---|---|---|
| 1 | `python -m alembic upgrade head` | 成功 |
| 2 | `python -m pytest -q` | 全部通过 |
| 3 | `python -m pytest -m live -q` | 全部通过 |
| 4 | `python -m scripts.seed_admin && python -m scripts.seed_demo` | 内置工具、演示 Agent 创建成功，重复执行无变化 |
| 5 | 前端工具页对 `calculator` 测试 `{"expression": "(1+2)*3"}` | 返回 9 |
| 6 | 前端工具页创建一个 URL 为 `http://127.0.0.1:8080/health` 的 HTTP 工具并测试 | 被拒绝，提示禁止访问内网地址 |
| 7 | 进入"平台助手"详情页，点击"测试对话"，问"这个平台的知识库支持哪些文件格式？" | 流式回答，知识检索标签页显示命中片段，回答中有引用编号 |
| 8 | 接着问"今天星期几？" | 工具调用标签页显示 `get_current_time` 的调用和结果 |
| 9 | 刷新页面后查询数据库 `messages` 表 | 两轮对话的消息完整，`trace` 有内容 |
| 10 | `cd app && npx tsc -b` | 本任务改动的文件不新增类型错误 |
