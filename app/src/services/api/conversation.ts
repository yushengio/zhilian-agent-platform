import { apiClient } from './client';
import type {
  Conversation,
  ConversationDetail,
  ConversationFilters,
  PageResult,
  TraceStep,
} from '../types/conversation';

export const apiConversationService = {
  getConversations(params: ConversationFilters = {}): Promise<PageResult<Conversation>> {
    return apiClient.get('/conversations', { params: params as Record<string, unknown> });
  },
  getConversation(id: number | string): Promise<ConversationDetail> {
    return apiClient.get(`/conversations/${id}`);
  },
  getTraceSteps(messageId: number): Promise<TraceStep[]> {
    return apiClient.get(`/messages/${messageId}/trace`);
  },
  getTags(): Promise<Array<{ tag: string; count: number }>> {
    return apiClient.get('/conversations/tags');
  },
  annotate(
    id: number,
    data: { satisfaction: 'positive' | 'negative' | null; tags: string[] },
  ): Promise<unknown> {
    return apiClient.put(`/conversations/${id}/annotation`, data);
  },
  feedback(
    messageId: number,
    data: { feedback: 'like' | 'dislike' | null; comment?: string },
  ): Promise<unknown> {
    return apiClient.post(`/messages/${messageId}/feedback`, data);
  },
  async exportConversation(id: number | string, format: 'json' | 'markdown') {
    return apiClient.getBlob(`/conversations/${id}/export`, { format });
  },
  async exportCsv(params: ConversationFilters) {
    return apiClient.getBlob('/conversations/export', params as Record<string, unknown>);
  },
};
