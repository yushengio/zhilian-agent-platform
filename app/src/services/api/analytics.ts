import { apiClient } from './client';
import type { CostStats, EvaluationStats, UsageStats } from '../types/analytics';

export type AnalyticsFilters = {
  period?: string;
  start_date?: string;
  end_date?: string;
  agent_id?: number;
  model_id?: number;
  currency?: string;
};

export const apiAnalyticsService = {
  getUsageStats(params: AnalyticsFilters = {}): Promise<UsageStats> {
    return apiClient.get('/analytics/usage', { params });
  },
  getCostStats(params: AnalyticsFilters = {}): Promise<CostStats> {
    return apiClient.get('/analytics/cost', { params });
  },
  getEvaluationStats(params: AnalyticsFilters = {}): Promise<EvaluationStats> {
    return apiClient.get('/analytics/evaluation', { params });
  },
  exportReport(
    type: 'usage' | 'cost' | 'evaluation',
    format = 'csv',
    params: AnalyticsFilters = {},
  ) {
    return apiClient.getBlob(`/analytics/${type}/export`, { ...params, format });
  },
};
