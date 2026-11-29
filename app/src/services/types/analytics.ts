export interface DateRange {
  start_date: string;
  end_date: string;
}
export interface CurrencyAmounts {
  currency?: string;
  costs_by_currency?: Record<string, string>;
}
export interface DailyUsage extends CurrencyAmounts {
  date: string;
  calls: number;
  tokens: number;
  cost: string;
  avg_latency_ms: number;
  success_rate: number;
}
export interface UsageStats {
  range: DateRange;
  overview: CurrencyAmounts & {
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
  by_agent: Array<
    CurrencyAmounts & {
      agent_id: number | null;
      agent_name: string;
      calls: number;
      tokens: number;
      cost: string;
      success_rate: number;
      avg_latency_ms: number;
    }
  >;
  by_model: Array<
    CurrencyAmounts & {
      model_id: number | null;
      model_name: string;
      calls: number;
      tokens: number;
      cost: string;
      avg_latency_ms: number;
    }
  >;
  by_source: Array<
    CurrencyAmounts & { source: string; calls: number; tokens: number; cost: string }
  >;
}
export interface CostStats {
  range: DateRange;
  currency: string;
  overview: CurrencyAmounts & {
    total_cost: string;
    chat_cost: string;
    embedding_cost: string;
    compare: number | null;
  };
  daily: Array<CurrencyAmounts & { date: string; chat: string; embedding: string; total: string }>;
  by_model: Array<
    CurrencyAmounts & { model_name: string; cost: string; percentage: number; calls: number }
  >;
  by_agent: Array<
    CurrencyAmounts & {
      agent_id: number | null;
      agent_name: string;
      cost: string;
      percentage: number;
    }
  >;
  forecast: CurrencyAmounts & { month_to_date: string; projected_month: string; method: string };
  budget: { monthly_budget: string; used_ratio: number; currency?: string; spent?: string };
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

export function formatMoney(value: string, currency = 'UNKNOWN'): string {
  const amount = Number(value);
  const label =
    currency === 'CNY'
      ? '¥'
      : currency === 'UNKNOWN'
        ? '未知币种 '
        : /^[A-Z]{3}$/.test(currency)
          ? `${currency} `
          : `未知币种（${currency}） `;
  return `${label}${Number.isFinite(amount) ? amount.toFixed(4) : '0.0000'}`;
}

export function formatCosts(
  costs: Record<string, string> | undefined,
  fallbackValue = '0',
  fallbackCurrency = 'UNKNOWN',
): string {
  const entries = Object.entries(costs ?? {}).sort(([left], [right]) => left.localeCompare(right));
  return entries.length
    ? entries.map(([currency, value]) => formatMoney(value, currency)).join(' + ')
    : formatMoney(fallbackValue, fallbackCurrency);
}
