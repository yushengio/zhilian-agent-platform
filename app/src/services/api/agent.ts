import { apiClient } from './client';
import type { PromptVariableSchema } from './prompt';
import { streamSSE, type StreamEvent } from './sse';

export interface AgentConfig {
  system_prompt: string;
  prompt_id: number | null;
  variables?: PromptVariableSchema[];
  temperature: number;
  max_tokens: number;
  top_p: number;
  rag_enabled: boolean;
  knowledge_base_ids: number[];
  retrieval_strategy: 'vector' | 'fulltext' | 'hybrid';
  top_k: number;
  similarity_threshold: number;
  tools_enabled: boolean;
  tool_ids: number[];
  welcome_message: string;
  suggested_questions: string[];
  max_turns: number;
  timeout: number;
}

export interface AgentRead {
  id: number;
  name: string;
  description: string | null;
  type: string;
  status: string;
  model_id: number | null;
  config: AgentConfig | null;
  success_rate: number;
  call_count_7d: number;
  version: string;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface AgentVersionRead {
  id: number;
  agent_id: number;
  version: string;
  config: AgentConfig | null;
  model_id?: number | null;
  model_selection_source?: 'published' | 'legacy_current' | 'legacy_unknown';
  changelog: string | null;
  is_current: boolean;
  published_by: string | null;
  published_at: string | null;
}

export interface PageResult<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface AgentChatEvent extends StreamEvent {
  variables?: Record<string, string | number | boolean> | null;
  conversation_id?: number;
  message_id?: number;
  message?: string;
  delta?: string;
  chunks?: Array<{
    segment_id: number;
    document_name: string;
    position: number;
    score: number;
    content: string;
  }>;
  id?: string;
  name?: string;
  arguments?: Record<string, unknown>;
  output?: unknown;
  success?: boolean;
  latency_ms?: number;
  prompt_tokens?: number;
  completion_tokens?: number;
  total_tokens?: number;
  cost?: string;
  currency?: string;
  costs_by_currency?: Record<string, string>;
  status?: string;
  round?: number;
  model?: string;
  trace?: unknown[];
}

export const apiAgentService = {
  async getAgents(params?: {
    page?: number;
    page_size?: number;
    keyword?: string;
  }): Promise<PageResult<AgentRead>> {
    return apiClient.get('/agents', { params });
  },

  async getAgent(id: number): Promise<AgentRead> {
    return apiClient.get(`/agents/${id}`);
  },

  async createAgent(data: {
    name: string;
    type: string;
    description?: string;
    model_id?: number | null;
    config?: AgentConfig;
  }): Promise<AgentRead> {
    return apiClient.post('/agents', data);
  },

  async updateAgent(
    id: number,
    data: Partial<{
      name: string;
      description: string;
      type: string;
      model_id: number | null;
      config: AgentConfig;
    }>,
  ): Promise<AgentRead> {
    return apiClient.put(`/agents/${id}`, data);
  },

  async deleteAgent(id: number, force = false): Promise<void> {
    return apiClient.delete(`/agents/${id}${force ? '?force=true' : ''}`);
  },

  async startAgent(id: number): Promise<AgentRead> {
    return apiClient.post(`/agents/${id}/start`);
  },

  async stopAgent(id: number): Promise<AgentRead> {
    return apiClient.post(`/agents/${id}/stop`);
  },

  async publishAgent(id: number, changelog?: string): Promise<AgentRead> {
    return apiClient.post(`/agents/${id}/publish`, { changelog });
  },

  async getAgentVersions(id: number): Promise<AgentVersionRead[]> {
    return apiClient.get(`/agents/${id}/versions`);
  },

  async rollbackAgent(id: number, version: string | number): Promise<AgentRead> {
    return apiClient.post(
      `/agents/${id}/rollback`,
      typeof version === 'number' ? { version_id: version } : { version },
    );
  },

  async chat(
    id: number,
    body: {
      message: string;
      conversation_id: number | null;
      use_draft: boolean;
      variables?: Record<string, string | number | boolean>;
    },
    onEvent: (event: string, data: AgentChatEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    return streamSSE<AgentChatEvent>(`/agents/${id}/chat`, body, {
      onData: (data) => onEvent('message', data),
      onEvent,
      signal,
    });
  },
};
