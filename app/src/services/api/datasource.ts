import { apiClient } from './client';
export interface DatasourceWrite {
  name: string;
  host: string;
  port: number;
  database: string;
  username: string;
  password: string;
  status: 'enabled' | 'disabled';
}
export interface Datasource extends DatasourceWrite {
  id: number;
  created_by?: string | null;
}
export const datasourceService = {
  list: (page = 1, page_size = 20) =>
    apiClient.get<{ items: Datasource[]; total: number; page: number; page_size: number }>(
      '/tool-datasources',
      { params: { page, page_size } },
    ),
  create: (data: DatasourceWrite) => apiClient.post<Datasource>('/tool-datasources', data),
  update: (id: number, data: DatasourceWrite) =>
    apiClient.put<Datasource>(`/tool-datasources/${id}`, data),
  remove: (id: number) => apiClient.delete<void>(`/tool-datasources/${id}`),
  test: (id: number) =>
    apiClient.post<{ success: boolean; message: string }>(`/tool-datasources/${id}/test`),
};
