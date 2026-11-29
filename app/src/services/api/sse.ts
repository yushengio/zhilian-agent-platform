import { API_BASE } from '../config';
import { tokenStorage } from './client';

export interface StreamEvent {
  conversation_id?: number;
  choices?: Array<{
    delta?: { content?: string; reasoning_content?: string; tool_calls?: unknown[] };
  }>;
  usage?: { prompt_tokens?: number; completion_tokens?: number; total_tokens?: number };
  latency_ms?: number;
  first_token_ms?: number | null;
  error?: { message?: string };
}

export interface StreamSSEOptions<T> {
  onData: (data: T) => void;
  onEvent?: (event: string, data: T) => void;
  onError?: (error: Error) => void;
  signal?: AbortSignal;
}

export async function streamSSE<T extends StreamEvent>(
  path: string,
  body: unknown,
  options: StreamSSEOptions<T>,
): Promise<void> {
  const token = tokenStorage.get();
  const response = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(body),
    signal: options.signal,
  });

  if (response.status === 401) {
    tokenStorage.remove();
    window.location.href = '/login';
    throw new Error('登录状态已过期');
  }

  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(
      payload.message ||
        (typeof payload.detail === 'string' ? payload.detail : null) ||
        `请求失败（HTTP ${response.status}）`,
    );
  }

  if (!response.headers.get('content-type')?.includes('text/event-stream')) {
    const payload = (await response.json()) as { message?: string; data?: { message?: string } };
    throw new Error(payload.message ?? payload.data?.message ?? '模型请求失败');
  }

  if (!response.body) throw new Error('服务器没有返回流式响应');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let finished = false;
  let warned = false;

  const dispatch = (event: string): boolean => {
    const lines = event.split('\n');
    const eventName =
      lines
        .find((line) => line.startsWith('event:'))
        ?.slice(6)
        .trim() || 'message';
    const data = lines
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trimStart())
      .join('\n');
    if (!data) return false;
    if (data.trim() === '[DONE]') return true;
    let parsed: T;
    try {
      parsed = JSON.parse(data) as T;
    } catch {
      if (!warned) {
        console.warn('忽略格式错误的流式事件');
        warned = true;
      }
      return false;
    }
    if (parsed.error) options.onError?.(new Error(parsed.error.message ?? '模型调用失败'));
    else if (options.onEvent) options.onEvent(eventName, parsed);
    else options.onData(parsed);
    return false;
  };

  try {
    while (!finished) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done }).replace(/\r\n/g, '\n');
      const events = buffer.split('\n\n');
      buffer = events.pop() ?? '';
      for (const event of events) {
        if (dispatch(event)) {
          finished = true;
          break;
        }
      }
      if (done) {
        if (buffer && dispatch(buffer)) finished = true;
        break;
      }
    }
  } finally {
    try {
      await reader.cancel();
    } catch {
      /* 连接已关闭时取消可能失败，仍需释放锁。 */
    }
    reader.releaseLock();
  }
}
