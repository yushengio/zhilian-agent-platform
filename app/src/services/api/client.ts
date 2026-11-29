import { API_BASE } from '../config';
import { toast } from 'sonner';

// Token 管理
export const tokenStorage = {
  get: () => localStorage.getItem('access_token'),
  set: (token: string) => localStorage.setItem('access_token', token),
  remove: () => localStorage.removeItem('access_token'),
};

export class ApiClient {
  private baseUrl: string;

  constructor(baseUrl: string) {
    this.baseUrl = baseUrl;
  }

  private getHeaders(): Record<string, string> {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    const token = tokenStorage.get();
    if (token) headers['Authorization'] = `Bearer ${token}`;
    return headers;
  }

  private async handleResponse<T>(res: Response): Promise<T> {
    if (res.status === 401) {
      tokenStorage.remove();
      window.location.href = '/login';
      throw new Error('Unauthorized');
    }
    const json: unknown = await res.json().catch(() => ({}));
    if (!res.ok) {
      const message =
        typeof json === 'object' &&
        json !== null &&
        'message' in json &&
        typeof json.message === 'string'
          ? json.message
          : typeof json === 'object' &&
              json !== null &&
              'detail' in json &&
              typeof json.detail === 'string'
            ? json.detail
            : `请求失败（HTTP ${res.status}）`;
      toast.error(message);
      throw new Error(message);
    }
    // 业务错误码
    if (
      typeof json === 'object' &&
      json !== null &&
      'code' in json &&
      json.code !== 200 &&
      json.code !== 0
    ) {
      const message =
        'message' in json && typeof json.message === 'string' ? json.message : '请求失败';
      toast.error(message);
      throw new Error(message);
    }
    return typeof json === 'object' && json !== null && 'data' in json
      ? (json.data as T)
      : (json as T);
  }

  private async request(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
    try {
      return await fetch(input, init);
    } catch (error) {
      const message =
        error instanceof Error && error.message !== 'Failed to fetch'
          ? error.message
          : '无法连接后端服务，请确认后端已启动后重试。';
      toast.error(message);
      throw new Error(message);
    }
  }

  async get<T>(path: string, options?: { params?: Record<string, unknown> }): Promise<T> {
    const url = new URL(`${this.baseUrl}${path}`, window.location.origin);
    if (options?.params) {
      Object.entries(options.params).forEach(([key, value]) => {
        if (value !== undefined && value !== null) {
          url.searchParams.set(key, String(value));
        }
      });
    }
    const res = await this.request(url.toString(), { headers: this.getHeaders() });
    return this.handleResponse<T>(res);
  }

  async getBlob(
    path: string,
    params?: Record<string, unknown>,
  ): Promise<{ blob: Blob; filename: string }> {
    const url = new URL(`${this.baseUrl}${path}`, window.location.origin);
    Object.entries(params || {}).forEach(([key, value]) => {
      if (value !== undefined && value !== null) url.searchParams.set(key, String(value));
    });
    const res = await this.request(url.toString(), { headers: this.getHeaders() });
    if (res.status === 401) {
      tokenStorage.remove();
      window.location.href = '/login';
      throw new Error('Unauthorized');
    }
    if (!res.ok) await this.handleResponse(res);
    const disposition = res.headers.get('Content-Disposition') || '';
    const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
    const plain = disposition.match(/filename="?([^";]+)"?/i)?.[1];
    let filename = 'download';
    try {
      filename = encoded ? decodeURIComponent(encoded) : plain || filename;
    } catch {
      filename = plain || filename;
    }
    return { blob: await res.blob(), filename };
  }

  private notifySuccess(result: unknown, message: string | false = '操作成功') {
    if (message === false) return;
    if (
      typeof result === 'object' &&
      result !== null &&
      'success' in result &&
      result.success === false
    )
      return;
    toast.success(message);
  }

  async post<T>(path: string, body?: unknown): Promise<T> {
    const isFormData = body instanceof FormData;
    const headers = this.getHeaders();
    if (isFormData) delete headers['Content-Type']; // let browser set multipart boundary
    const res = await this.request(`${this.baseUrl}${path}`, {
      method: 'POST',
      headers,
      body: isFormData ? body : body ? JSON.stringify(body) : undefined,
    });
    const result = await this.handleResponse<T>(res);
    this.notifySuccess(result);
    return result;
  }

  async put<T>(
    path: string,
    body?: unknown,
    options?: { successMessage?: string | false },
  ): Promise<T> {
    const res = await this.request(`${this.baseUrl}${path}`, {
      method: 'PUT',
      headers: this.getHeaders(),
      body: body ? JSON.stringify(body) : undefined,
    });
    const result = await this.handleResponse<T>(res);
    this.notifySuccess(result, options?.successMessage);
    return result;
  }

  async delete<T>(path: string): Promise<T> {
    const res = await this.request(`${this.baseUrl}${path}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    });
    const result = await this.handleResponse<T>(res);
    this.notifySuccess(result);
    return result;
  }

  async deleteWithBody<T>(path: string, body?: unknown): Promise<T> {
    const res = await this.request(`${this.baseUrl}${path}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
      body: body ? JSON.stringify(body) : undefined,
    });
    const result = await this.handleResponse<T>(res);
    this.notifySuccess(result);
    return result;
  }
}

export const apiClient = new ApiClient(API_BASE);
