import { useLoadError } from '@/hooks/loadError';
import { conversationService } from '@/services/conversation';
import type {
  ConversationDetail as ConversationData,
  TraceStep,
} from '@/services/types/conversation';
import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
function download(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
export default function useConversationDetail() {
  const reportLoadError = useLoadError();
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [conversation, setConversation] = useState<ConversationData | null>(null);
  const [loading, setLoading] = useState(true);
  const [traceId, setTraceId] = useState<number | null>(null);
  const [trace, setTrace] = useState<TraceStep[]>([]);
  const [tags, setTags] = useState('');
  const [satisfaction, setSatisfaction] = useState<'positive' | 'negative' | ''>('');
  const [commentId, setCommentId] = useState<number | null>(null);
  const [comment, setComment] = useState('');
  useEffect(() => {
    if (!id) return;
    conversationService
      .getConversation(id)
      .then((data) => {
        setConversation(data);
        setTags(data.tags.join(', '));
        setSatisfaction(data.satisfaction || '');
      })
      .catch(() => reportLoadError())
      .finally(() => setLoading(false));
  }, [id, reportLoadError]);
  const showTrace = async (messageId: number) => {
    if (traceId === messageId) {
      setTraceId(null);
      return;
    }
    try {
      setTrace(await conversationService.getTraceSteps(messageId));
      setTraceId(messageId);
    } catch {
      void 0;
    }
  };
  const saveAnnotation = async () => {
    if (!conversation) return;
    try {
      await conversationService.annotate(conversation.id, {
        satisfaction: satisfaction || null,
        tags: tags
          .split(',')
          .map((x) => x.trim())
          .filter(Boolean),
      });
      setConversation({
        ...conversation,
        tags: tags
          .split(',')
          .map((x) => x.trim())
          .filter(Boolean),
        satisfaction: satisfaction || null,
      });
    } catch {
      void 0;
    }
  };
  const exportAs = async (format: 'json' | 'markdown') => {
    try {
      const file = await conversationService.exportConversation(id!, format);
      download(file.blob, file.filename);
    } catch {
      void 0;
    }
  };
  const feedback = async (messageId: number, value: 'like' | 'dislike' | null) => {
    try {
      await conversationService.feedback(messageId, {
        feedback: value,
        comment: value === 'dislike' ? comment || undefined : undefined,
      });
      const updated = await conversationService.getConversation(id!);
      setConversation(updated);
      setCommentId(null);
      setComment('');
    } catch {
      void 0;
    }
  };
  return {
    id,
    navigate,
    conversation,
    setConversation,
    loading,
    setLoading,
    traceId,
    setTraceId,
    trace,
    setTrace,
    tags,
    setTags,
    satisfaction,
    setSatisfaction,
    commentId,
    setCommentId,
    comment,
    setComment,
    showTrace,
    saveAnnotation,
    exportAs,
    feedback,
  };
}
