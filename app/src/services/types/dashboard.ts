export interface DashboardStats {
  today_calls: number;
  today_tokens: number;
  today_cost: string;
  currency?: string;
  costs_by_currency?: Record<string, string>;
  today_calls_trend: number | null;
  today_tokens_trend: number | null;
  today_cost_trend: number | null;
  agent_count: number;
  active_agent_count: number;
}
export interface TrendData {
  date: string;
  calls: number;
  tokens: number;
}
export interface AgentRanking {
  agent_id: number;
  agent_name: string;
  calls: number;
  success_rate: number;
  avg_latency_ms: number;
}
export interface Alert {
  level: 'warning' | 'error';
  message: string;
  time: string;
  link: string;
}
export interface ResourceUsage {
  name: string;
  used: number;
  total?: number;
  percentage?: number;
  unit: string;
}
