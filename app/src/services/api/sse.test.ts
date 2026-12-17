import { describe, expect, it, vi } from 'vitest';
import { streamSSE, type StreamEvent } from './sse';

function streamResponse(chunks: string[]) {
  const encoder = new TextEncoder();
  return byteStreamResponse(chunks.map((chunk) => encoder.encode(chunk)));
}

function byteStreamResponse(chunks: Uint8Array[]) {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk);
      controller.close();
    },
  });
  return new Response(body, { headers: { 'Content-Type': 'text/event-stream' } });
}

describe('streamSSE', () => {
  it.each(['\n', '\r\n', '\r'])(
    'parses single-byte UTF-8 chunks with %j framing',
    async (newline) => {
      const onEvent = vi.fn();
      const payload = [
        ': 心跳',
        'event: token',
        'data: {"choices":[{"delta":{"content":"你好"}}],',
        'data: "conversation_id":1}',
        '',
        'data: {"usage":{"total_tokens":2}}',
        '',
        'data: [DONE]',
        '',
        'data: {"conversation_id":99}',
        '',
        '',
      ].join(newline);
      const bytes = new TextEncoder().encode(payload);
      vi.stubGlobal(
        'fetch',
        vi
          .fn()
          .mockResolvedValue(
            byteStreamResponse(Array.from(bytes, (byte) => new Uint8Array([byte]))),
          ),
      );
      await streamSSE('/stream', {}, { onData: vi.fn(), onEvent });
      expect(onEvent.mock.calls).toEqual([
        ['token', { choices: [{ delta: { content: '你好' } }], conversation_id: 1 }],
        ['message', { usage: { total_tokens: 2 } }],
      ]);
    },
  );

  it('handles mixed newline styles and a final unterminated data line', async () => {
    const onData = vi.fn();
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValue(
          streamResponse([
            'data: {"conversation_id":1}\r',
            '\n\r',
            '\ndata: {"conversation_id":2}\n\ndata: {"conversation_id":3}',
          ]),
        ),
    );
    await streamSSE('/stream', {}, { onData });
    expect(onData.mock.calls).toEqual([
      [{ conversation_id: 1 }],
      [{ conversation_id: 2 }],
      [{ conversation_id: 3 }],
    ]);
  });

  it('does not dispatch bytes after DONE in the same chunk', async () => {
    const onData = vi.fn();
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValue(
          streamResponse([
            'data: {"conversation_id":1}\r\n\r\ndata: [DONE]\r\n\r\ndata: {"conversation_id":99}',
          ]),
        ),
    );
    await streamSSE('/stream', {}, { onData });
    expect(onData.mock.calls).toEqual([[{ conversation_id: 1 }]]);
  });

  it('parses default and named events and a data line split across chunks', async () => {
    const onEvent = vi.fn();
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValue(
          streamResponse([
            'data: {"value":',
            '1}\n\nevent: token\ndata: {"value":2}\n\ndata: [DONE]\n\n',
          ]),
        ),
    );
    await streamSSE<StreamEvent & { value: number }>('/stream', {}, { onData: vi.fn(), onEvent });
    expect(onEvent).toHaveBeenNthCalledWith(1, 'message', { value: 1 });
    expect(onEvent).toHaveBeenNthCalledWith(2, 'token', { value: 2 });
  });

  it('passes AbortSignal to fetch and rejects an aborted request', async () => {
    const controller = new AbortController();
    const fetchMock = vi.fn(
      (_url: string, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () =>
            reject(new DOMException('Aborted', 'AbortError')),
          );
        }),
    );
    vi.stubGlobal('fetch', fetchMock);
    const pending = streamSSE('/stream', {}, { onData: vi.fn(), signal: controller.signal });
    controller.abort();
    await expect(pending).rejects.toHaveProperty('name', 'AbortError');
    expect(fetchMock).toHaveBeenCalledOnce();
  });
});

it('shows the backend reason on HTTP403', async () => {
  vi.stubGlobal(
    'fetch',
    vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify({ message: '需要调试权限' }), { status: 403 }),
      ),
  );
  await expect(streamSSE('/test', {}, { onData: vi.fn() })).rejects.toThrow('需要调试权限');
});
it('skips malformed events and continues', async () => {
  const onData = vi.fn();
  const warning = vi.spyOn(console, 'warn').mockImplementation(() => {});
  vi.stubGlobal(
    'fetch',
    vi
      .fn()
      .mockResolvedValue(
        streamResponse(['data: broken\n\ndata: {"conversation_id":1}\n\ndata: [DONE]\n\n']),
      ),
  );
  await streamSSE('/test', {}, { onData });
  expect(onData).toHaveBeenCalledWith({ conversation_id: 1 });
  expect(warning).toHaveBeenCalledOnce();
});
it('cancels and releases the reader when reading throws', async () => {
  const reader = {
    read: vi.fn().mockRejectedValue(new Error('broken stream')),
    cancel: vi.fn().mockResolvedValue(undefined),
    releaseLock: vi.fn(),
  };
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'text/event-stream' }),
      body: { getReader: () => reader },
    }),
  );
  await expect(streamSSE('/test', {}, { onData: vi.fn() })).rejects.toThrow('broken stream');
  expect(reader.cancel).toHaveBeenCalledOnce();
  expect(reader.releaseLock).toHaveBeenCalledOnce();
});
