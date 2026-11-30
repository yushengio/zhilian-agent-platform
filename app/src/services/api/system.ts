import { apiClient } from './client';

// ---- 后端真实类型 ----
export interface BackendUser {
  id: number;
  username: string;
  email: string;
  is_active: boolean;
  is_superuser?: boolean;
  permissions?: string[];
}

export interface BackendUserWithRoles extends BackendUser {
  roles: BackendRole[];
}

export interface BackendRole {
  id: number;
  code: string;
  name: string;
  description: string | null;
  permissions: BackendPermission[];
}

export interface BackendPermission {
  id: number;
  code: string;
  name: string;
  description: string | null;
}

export interface PageResult<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export const apiSystemService = {
  // ---- 用户 ----
  async getUsers(params?: {
    page?: number;
    page_size?: number;
    keyword?: string;
  }): Promise<PageResult<BackendUser>> {
    return apiClient.get('/users/search', { params: params as Record<string, unknown> });
  },

  async getUser(id: number): Promise<BackendUserWithRoles> {
    return apiClient.get(`/users/${id}`);
  },

  async createUser(data: {
    username: string;
    email: string;
    password: string;
  }): Promise<BackendUser> {
    return apiClient.post('/users', data);
  },

  async deleteUser(id: number): Promise<void> {
    return apiClient.delete(`/users/${id}`);
  },

  async updateUser(
    id: number,
    data: { email?: string; is_active?: boolean },
  ): Promise<BackendUser> {
    return apiClient.put(`/users/${id}`, data);
  },
  async resetUserPassword(id: number): Promise<{ temporary_password: string }> {
    return apiClient.post(`/users/${id}/reset-password`, {});
  },
  async updateMyProfile(data: { email: string }): Promise<BackendUser> {
    return apiClient.put('/users/me', data, { successMessage: false });
  },
  async updateMyPassword(data: { old_password: string; new_password: string }): Promise<void> {
    return apiClient.put('/users/me/password', data, { successMessage: false });
  },

  async assignUserRoles(userId: number, roleIds: number[]): Promise<BackendUserWithRoles> {
    return apiClient.put(`/users/${userId}/roles`, { role_ids: roleIds });
  },

  async getCurrentUser(): Promise<BackendUser> {
    return apiClient.get('/users/me');
  },

  // ---- 角色 ----
  async getRoles(): Promise<BackendRole[]> {
    const result = await apiClient.get<PageResult<BackendRole>>('/roles', {
      params: { all: true },
    });
    return result.items;
  },

  async searchRoles(params?: {
    page?: number;
    page_size?: number;
    keyword?: string;
  }): Promise<PageResult<BackendRole>> {
    return apiClient.get('/roles/search', { params: params as Record<string, unknown> });
  },

  async getRole(id: number): Promise<BackendRole> {
    return apiClient.get(`/roles/${id}`);
  },

  async createRole(data: {
    code: string;
    name: string;
    description?: string;
  }): Promise<BackendRole> {
    return apiClient.post('/roles', data);
  },

  async updateRole(
    id: number,
    data: { name?: string; description?: string },
  ): Promise<BackendRole> {
    return apiClient.put(`/roles/${id}`, data);
  },

  async deleteRole(id: number): Promise<void> {
    return apiClient.delete(`/roles/${id}`);
  },

  async assignRolePermissions(roleId: number, permissionIds: number[]): Promise<BackendRole> {
    return apiClient.put(`/roles/${roleId}/permissions`, { permission_ids: permissionIds });
  },

  // ---- 权限 ----
  async getPermissions(): Promise<BackendPermission[]> {
    const result = await apiClient.get<PageResult<BackendPermission>>('/permissions', {
      params: { all: true },
    });
    return result.items;
  },

  async searchPermissions(params?: {
    page?: number;
    page_size?: number;
    keyword?: string;
  }): Promise<PageResult<BackendPermission>> {
    return apiClient.get('/permissions/search', { params: params as Record<string, unknown> });
  },

  async createPermission(data: {
    code: string;
    name: string;
    description?: string;
  }): Promise<BackendPermission> {
    return apiClient.post('/permissions', data);
  },

  async updatePermission(
    id: number,
    data: { name?: string; description?: string },
  ): Promise<BackendPermission> {
    return apiClient.put(`/permissions/${id}`, data);
  },

  async deletePermission(id: number): Promise<void> {
    return apiClient.delete(`/permissions/${id}`);
  },

  async getApiKeys(params?: {
    page?: number;
    page_size?: number;
    keyword?: string;
    status?: string;
  }) {
    return apiClient.get<PageResult<import('../types/system').ApiKey>>('/api-keys', {
      params: params as Record<string, unknown>,
    });
  },
  async createApiKey(data: {
    name: string;
    agent_ids: number[];
    rate_limit_per_minute: number;
    expires_in_days: number | null;
  }) {
    return apiClient.post<import('../types/system').CreatedApiKey>('/api-keys', data);
  },
  async updateApiKey(
    id: number,
    data: Partial<{
      name: string;
      agent_ids: number[];
      rate_limit_per_minute: number;
      status: 'active' | 'disabled';
    }>,
  ) {
    return apiClient.put(`/api-keys/${id}`, data);
  },
  async deleteApiKey(id: number) {
    return apiClient.delete(`/api-keys/${id}`);
  },
  async getAuditLogs(params?: Record<string, unknown>) {
    return apiClient.get<PageResult<import('../types/system').AuditLog>>('/audit-logs', { params });
  },
  async exportAuditLogs(params?: Record<string, unknown>) {
    return apiClient.getBlob('/audit-logs/export', params);
  },
  async getAlertRules() {
    return apiClient.get<import('../types/system').BackendAlertRule[]>('/alert-rules');
  },
  async createAlertRule(data: import('../types/system').AlertRuleInput) {
    return apiClient.post('/alert-rules', data);
  },
  async updateAlertRule(id: number, data: import('../types/system').AlertRuleInput) {
    return apiClient.put(`/alert-rules/${id}`, data);
  },
  async deleteAlertRule(id: number) {
    return apiClient.delete(`/alert-rules/${id}`);
  },
  async testAlertRule(id: number) {
    return apiClient.post<{
      metric_value: string;
      currency?: string;
      samples: number;
      threshold: string;
      would_fire: boolean;
    }>(`/alert-rules/${id}/test`, {});
  },
  async getAlertEvents(params?: Record<string, unknown>) {
    return apiClient.get<PageResult<import('../types/system').BackendAlertEvent>>('/alert-events', {
      params,
    });
  },
  async getAlertSummary() {
    return apiClient.get<Record<string, number>>('/alert-events/summary');
  },
  async acknowledgeAlert(id: number) {
    return apiClient.post(`/alert-events/${id}/acknowledge`, {});
  },
  async resolveAlert(id: number) {
    return apiClient.post(`/alert-events/${id}/resolve`, {});
  },
  async getSettings() {
    return apiClient.get<Record<string, import('../types/system').SettingValue>>('/settings');
  },
  async updateSettings(data: Record<string, unknown>) {
    return apiClient.put('/settings', data, { successMessage: false });
  },
  async getPublicSettings() {
    return apiClient.get<{ site_name: string }>('/settings/public');
  },
};
