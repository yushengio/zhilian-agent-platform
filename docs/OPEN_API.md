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
