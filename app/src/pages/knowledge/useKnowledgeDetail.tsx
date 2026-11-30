import { Badge } from '@/components/ui/badge';
import { useLoadError } from '@/hooks/loadError';
import type {
  DocumentRead,
  KnowledgeBaseConfig,
  KnowledgeBaseRead,
  SegmentRead,
} from '@/services/api/knowledge';
import { apiKnowledgeService } from '@/services/api/knowledge';
import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { toast } from 'sonner';
const PAGE_SIZE = 5;
export default function useKnowledgeDetail() {
  const reportLoadError = useLoadError();
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const kbId = Number(id);
  const [kb, setKb] = useState<KnowledgeBaseRead | null>(null);
  const [documents, setDocuments] = useState<DocumentRead[]>([]);
  const [docTotal, setDocTotal] = useState(0);
  const [docPage, setDocPage] = useState(1);
  const [uploading, setUploading] = useState(false);
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [docToDelete, setDocToDelete] = useState<number | null>(null);
  const [segDrawerOpen, setSegDrawerOpen] = useState(false);
  const [segDoc, setSegDoc] = useState<DocumentRead | null>(null);
  const [segments, setSegments] = useState<SegmentRead[]>([]);
  const [segTotal, setSegTotal] = useState(0);
  const [segPage, setSegPage] = useState(1);
  const [segLoading, setSegLoading] = useState(false);
  const [configForm, setConfigForm] = useState<KnowledgeBaseConfig>({});
  const [configSaving, setConfigSaving] = useState(false);
  const [reindexRequired, setReindexRequired] = useState(false);
  const loadKb = useCallback(async () => {
    try {
      const data = await apiKnowledgeService.getKnowledgeBase(kbId);
      setKb(data);
      setConfigForm({
        embedding_model: data.embedding_model,
        embedding_dim: data.embedding_dim,
        chunk_method: data.chunk_method,
        chunk_size: data.chunk_size,
        chunk_overlap: data.chunk_overlap,
        retrieval_strategy: data.retrieval_strategy,
        top_k: data.top_k,
        similarity_threshold: data.similarity_threshold,
      });
    } catch {
      reportLoadError();
    }
  }, [kbId, reportLoadError]);
  const loadDocuments = useCallback(async () => {
    try {
      const res = await apiKnowledgeService.getDocuments(kbId, {
        page: docPage,
        page_size: PAGE_SIZE,
      });
      setDocuments(res.items);
      setDocTotal(res.total);
    } catch {
      reportLoadError();
    }
  }, [kbId, docPage, reportLoadError]);
  const loadSegments = useCallback(async () => {
    if (!segDoc) return;
    try {
      setSegLoading(true);
      const res = await apiKnowledgeService.getDocumentSegments(kbId, segDoc.id, {
        page: segPage,
        page_size: PAGE_SIZE,
      });
      setSegments(res.items);
      setSegTotal(res.total);
    } catch {
      reportLoadError();
    } finally {
      setSegLoading(false);
    }
  }, [kbId, reportLoadError, segDoc, segPage]);
  useEffect(() => {
    void loadKb();
  }, [loadKb]);
  useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);
  useEffect(() => {
    if (
      kb?.status !== 'indexing' &&
      !documents.some((doc) => doc.status === 'pending' || doc.status === 'processing')
    )
      return;
    const timer = window.setInterval(() => {
      void loadDocuments();
      void loadKb();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [documents, kb?.status, loadDocuments, loadKb]);
  useEffect(() => {
    if (segDrawerOpen && segDoc) void loadSegments();
  }, [segDrawerOpen, segDoc, loadSegments]);
  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files?.length) return;
    try {
      setUploading(true);
      for (const file of Array.from(files)) {
        await apiKnowledgeService.uploadDocument(kbId, file);
      }
      loadDocuments();
      loadKb();
    } catch {
      void 0;
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  };
  const handleDelete = async () => {
    if (!docToDelete) return;
    try {
      await apiKnowledgeService.deleteDocument(kbId, docToDelete);
      loadDocuments();
      loadKb();
    } catch {
      void 0;
    } finally {
      setDeleteDialogOpen(false);
      setDocToDelete(null);
    }
  };
  const handleRetry = async (docId: number) => {
    try {
      await apiKnowledgeService.retryDocument(kbId, docId);
      loadDocuments();
    } catch {
      void 0;
    }
  };
  const openSegDrawer = (doc: DocumentRead) => {
    setSegDoc(doc);
    setSegPage(1);
    setSegDrawerOpen(true);
  };
  const handleSaveConfig = async () => {
    try {
      setConfigSaving(true);
      const updated = await apiKnowledgeService.updateKnowledgeBaseConfig(kbId, configForm);
      setKb(updated);
      setReindexRequired(Boolean(updated.reindex_required));
      toast.success(updated.reindex_required ? '配置已修改，需要重建索引后生效' : '配置已保存');
    } catch {
      void 0;
    } finally {
      setConfigSaving(false);
    }
  };
  const handleReindex = async () => {
    try {
      await apiKnowledgeService.reindex(kbId);
      setReindexRequired(false);
      await Promise.all([loadKb(), loadDocuments()]);
    } catch {
      void 0;
    }
  };
  const setConfig = (key: keyof KnowledgeBaseConfig, value: string | number) =>
    setConfigForm((prev) => ({ ...prev, [key]: value }));
  const statusBadge = (status: string) => {
    const map: Record<
      string,
      { label: string; variant: 'default' | 'secondary' | 'destructive' | 'outline' }
    > = {
      completed: { label: '已完成', variant: 'default' },
      processing: { label: '处理中', variant: 'secondary' },
      failed: { label: '失败', variant: 'destructive' },
      pending: { label: '等待中', variant: 'outline' },
      ready: { label: '就绪', variant: 'default' },
      indexing: { label: '索引中', variant: 'secondary' },
      empty: { label: '空', variant: 'outline' },
      error: { label: '错误', variant: 'destructive' },
    };
    const cfg = map[status] || { label: status, variant: 'outline' as const };
    return <Badge variant={cfg.variant}>{cfg.label}</Badge>;
  };
  return {
    id,
    navigate,
    kbId,
    kb,
    setKb,
    documents,
    setDocuments,
    docTotal,
    setDocTotal,
    docPage,
    setDocPage,
    uploading,
    setUploading,
    deleteDialogOpen,
    setDeleteDialogOpen,
    docToDelete,
    setDocToDelete,
    segDrawerOpen,
    setSegDrawerOpen,
    segDoc,
    setSegDoc,
    segments,
    setSegments,
    segTotal,
    setSegTotal,
    segPage,
    setSegPage,
    segLoading,
    setSegLoading,
    configForm,
    setConfigForm,
    configSaving,
    setConfigSaving,
    reindexRequired,
    setReindexRequired,
    loadKb,
    loadDocuments,
    loadSegments,
    handleUpload,
    handleDelete,
    handleRetry,
    openSegDrawer,
    handleSaveConfig,
    handleReindex,
    setConfig,
    statusBadge,
  };
}
