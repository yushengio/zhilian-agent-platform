export interface DateRange {
  start_date: string;
  end_date: string;
}
export interface DailyUsage {
  date: string;
  calls: number;
  tokens: number;
  cost: string;
  avg_latency_ms: number;
  success_rate: number;
}
export interface UsageStats {
  range: DateRange;
  overview: {
    total_calls: number;
    total_tokens: number;
    total_cost: string;
    currency: string;
    avg_latency_ms: number;
    avg_first_token_ms: number;
    success_rate: number;
    conversation_count: number;
    active_user_count: number;
    compare?: {
      total_calls: number | null;
      total_tokens: number | null;
      total_cost: number | null;
    };
  };
  daily: DailyUsage[];
  by_agent: Array<{
    agent_id: number | null;
    agent_name: string;
    calls: number;
    tokens: number;
    cost: string;
    success_rate: number;
    avg_latency_ms: number;
  }>;
  by_model: Array<{
    model_id: number | null;
    model_name: string;
    calls: number;
    tokens: number;
    cost: string;
    avg_latency_ms: number;
  }>;
  by_source: Array<{ source: string; calls: number; tokens: number; cost: string }>;
}
export interface CostStats {
  range: DateRange;
  currency: string;
  overview: {
    total_cost: string;
    chat_cost: string;
    embedding_cost: string;
    compare: number | null;
  };
  daily: Array<{ date: string; chat: string; embedding: string; total: string }>;
  by_model: Array<{ model_name: string; cost: string; percentage: number; calls: number }>;
  by_agent: Array<{
    agent_id: number | null;
    agent_name: string;
    cost: string;
    percentage: number;
  }>;
  forecast: { month_to_date: string; projected_month: string; method: string };
  budget: { monthly_budget: string; used_ratio: number };
}
export interface EvaluationStats {
  range: DateRange;
  overview: {
    feedback_count: number;
    like_rate: number;
    dislike_rate: number;
    annotated_conversation_count: number;
    annotation_coverage: number;
    error_rate: number;
    avg_latency_ms: number;
  };
  daily: Array<{ date: string; likes: number; dislikes: number; like_rate: number }>;
  by_agent: Array<{
    agent_id: number;
    agent_name: string;
    feedback_count: number;
    like_rate: number;
    error_rate: number;
    needs_attention: boolean;
  }>;
  top_tags: Array<{ tag: string; count: number }>;
  recent_dislikes: Array<{
    message_id: number;
    conversation_id: number;
    agent_name: string;
    comment: string | null;
    content_preview: string;
    created_at: string;
  }>;
}

export function formatMoney(value: string, currency = 'CNY'): string {
  const amount = Number(value);
  return `${currency === 'CNY' ? '¥' : `${currency} `}${Number.isFinite(amount) ? amount.toFixed(4) : '0.0000'}`;
}
