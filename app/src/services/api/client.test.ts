import { afterEach, describe, expect, it, vi } from 'vitest';
import { toast } from 'sonner';
import { ApiClient, apiClient, tokenStorage } from './client';

describe('apiClient', () => {
  afterEach(() => {
    tokenStorage.remove();
  });

  it('clears the token after an unauthorized response', async () => {
    tokenStorage.set('expired-token');
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 401 })));
    await expect(apiClient.get('/private')).rejects.toThrow('Unauthorized');
    expect(tokenStorage.get()).toBeNull();
  });

  it('throws the backend message for a business error', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(Response.json({ code: 400, message: '字段校验失败' })),
    );
    await expect(apiClient.post('/items', {})).rejects.toThrow('字段校验失败');
  });

  it('decodes UTF-8 filenames from blob responses', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response('csv', {
          headers: {
            'Content-Disposition': "attachment; filename*=UTF-8''%E5%AE%A1%E8%AE%A1.csv",
          },
        }),
      ),
    );
    const result = await apiClient.getBlob('/audit/export');
    expect(result.filename).toBe('审计.csv');
    expect(await result.blob.text()).toBe('csv');
  });

  it('resolves GET requests when the API base is same-origin relative', async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ code: 200, data: [] }));
    vi.stubGlobal('fetch', fetchMock);
    await new ApiClient('/api/v1').get('/knowledge-bases');
    expect(fetchMock).toHaveBeenCalledWith(
      `${window.location.origin}/api/v1/knowledge-bases`,
      expect.any(Object),
    );
  });
});

it('does not toast success when a provider test reports failure', async () => {
  const success = vi.spyOn(toast, 'success');
  vi.stubGlobal(
    'fetch',
    vi
      .fn()
      .mockResolvedValue(
        Response.json({ code: 200, data: { success: false, message: '连接失败' } }),
      ),
  );
  await apiClient.post('/providers/1/test');
  expect(success).not.toHaveBeenCalled();
  success.mockRestore();
});
