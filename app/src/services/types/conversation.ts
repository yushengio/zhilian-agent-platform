export type ConversationStatus = 'active' | 'completed' | 'error';

export interface Conversation {
  id: number;
  title: string;
  agent_id: number | null;
  agent_name: string;
  agent_version: string;
  user_id: number | null;
  user_name: string | null;
  source: 'debug' | 'api';
  status: ConversationStatus;
  message_count: number;
  total_tokens: number;
  total_cost: string;
  currency: string;
  costs_by_currency?: Record<string, string>;
  avg_latency_ms: number;
  satisfaction: 'positive' | 'negative' | null;
  tags: string[];
  has_error: boolean;
  has_negative_feedback: boolean;
  created_at: string;
  last_message_at: string | null;
}

export interface ConversationMessage {
  id: number;
  role: 'user' | 'assistant' | 'tool';
  content: string;
  reasoning_content: string | null;
  tool_calls: Array<Record<string, unknown>> | null;
  tool_call_id: string | null;
  model_name: string | null;
  prompt_tokens: number;
  completion_tokens: number;
  latency_ms: number;
  first_token_ms: number | null;
  cost: string;
  currency?: string;
  costs_by_currency?: Record<string, string>;
  status: 'success' | 'error' | 'cancelled';
  error_message: string | null;
  feedback: 'like' | 'dislike' | null;
  feedback_comment: string | null;
  created_at: string;
}

export interface ConversationDetail extends Conversation {
  messages: ConversationMessage[];
}

export interface TraceStep {
  type: 'retrieval' | 'llm' | 'tool';
  name: string;
  started_at?: number;
  duration_ms: number;
  detail: Record<string, unknown>;
}

export interface ConversationFilters {
  page?: number;
  page_size?: number;
  keyword?: string;
  agent_id?: number;
  user_id?: number;
  status?: ConversationStatus;
  source?: string;
  satisfaction?: 'positive' | 'negative' | 'none';
  tag?: string;
  start_date?: string;
  end_date?: string;
  period?: 'today' | '7d' | '30d' | '90d';
  sort?: 'last_message_at' | 'total_tokens' | 'total_cost';
}

export interface PageResult<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
