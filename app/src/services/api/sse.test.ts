import { describe, expect, it, vi } from 'vitest';
import { streamSSE, type StreamEvent } from './sse';

function streamResponse(chunks: string[]) {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
  return new Response(body, { headers: { 'Content-Type': 'text/event-stream' } });
}

describe('streamSSE', () => {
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
