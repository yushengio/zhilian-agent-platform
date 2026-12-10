#辰光 Agent Open API

## 认证与限制

创建 API Key 后，完整 Key 只显示一次。请求使用 `Authorization: Bearer cg_live_...`。每个 Key 都有每分钟固定窗口限流（默认 60 次）；超过时返回 HTTP 429 和 `Retry-After: 60`。API Key 只能调用允许范围内且已启动、已发布的 Agent。

开放接口使用最近发布的 Agent 配置，不接受 JWT，也不会向调用方发送检索片段、内部工具参数或推理内容。`stream` 默认为 true；同一个 Key 只能继续它自己创建的会话。

## curl 流式调用

```bash
curl -N http://localhost:8080/api/v1/open/agents/1/chat \
  -H "Authorization: Bearer cg_live_REPLACE_WITH_YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message":"你好","stream":true}'
```

响应是具名 SSE 事件：`conversation`、`token`、`done`、`error`。

## Python 非流式调用

```python
import requests

response = requests.post(
    "http://localhost:8080/api/v1/open/agents/1/chat",
    headers={"Authorization": "Bearer cg_live_REPLACE_WITH_YOUR_KEY"},
    json={"message": "你好", "stream": False},
    timeout=90,
)
response.raise_for_status()
print(response.json())
```

`conversation_id` 可用于同一 API Key 的多轮会话；更换 Key 后不能访问旧会话。

## 提示词变量

Agent 配置的 `variables` 定义随发布版本冻结。请求可传 `variables` 对象，最多 20 项，值为字符串、数字或布尔值，字符串最长 2000。仅替换系统提示词中的 `{{name}}`（允许名称两侧空格），不执行表达式，也不递归解析替换值。请求值覆盖默认值；缺少必填、未知变量或类型错误返回业务码 `45010`。number 可传数字字符串，boolean 可传 true/false 或对应字符串。可选无值替换为空串；未定义占位符原样保留。空定义的旧 Agent 保持提示词原文。

```json
{"message":"你好","stream":true,"variables":{"customer":"演示客户","count":3,"enabled":false}}
```

首条请求确定的最终变量值存入会话。后续省略 `variables` 自动沿用；显式传入的最终值若不同则返回 `45011`，需新开会话。为避免歧义，续聊建议省略该字段。调试接口 `/agents/{id}/chat` 使用相同规则，`use_draft=false` 与开放接口都读取发布快照。

调试 SSE 的 `debug` 事件提示未定义占位符的名称；开放接口不发送该事件。变量值不写应用日志。会话详情按已有权限返回 `variables`，会话列表不返回。
