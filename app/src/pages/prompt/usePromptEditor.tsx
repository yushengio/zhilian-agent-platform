import { promptSchema } from '@/lib/schemas';
import type { PromptVariableSchema } from '@/services/api/prompt';
import { apiPromptService } from '@/services/api/prompt';
import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
const DEFAULT_CONTENT = `# 角色设定\n你是{{company}}的专业助手。\n\n# 任务要求\n1. 友好专业\n2. 准确回答\n\n当前产品: {{product}}`;
export default function usePromptEditor() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const isEdit = Boolean(id);
  const [pageLoading, setPageLoading] = useState(isEdit);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [formData, setFormData] = useState({
    name: '',
    description: '',
    category: 'general',
    tags: [] as string[],
    content: DEFAULT_CONTENT,
    variables: [] as PromptVariableSchema[],
  });
  const [newTag, setNewTag] = useState('');
  const [newVar, setNewVar] = useState<PromptVariableSchema>({
    name: '',
    type: 'string',
    description: '',
    required: true,
  });
  const [publishDialogOpen, setPublishDialogOpen] = useState(false);
  const [changelog, setChangelog] = useState('');
  const [testValues, setTestValues] = useState<Record<string, string>>({});
  const loadPrompt = useCallback(async () => {
    if (!isEdit) return;
    try {
      setPageLoading(true);
      setError(null);
      const p = await apiPromptService.getPrompt(Number(id));
      setFormData({
        name: p.name,
        description: p.description ?? '',
        category: p.category,
        tags: p.tags,
        content: p.content,
        variables: p.variables,
      });
    } catch {
      setError('加载 Prompt 失败，请刷新重试');
    } finally {
      setPageLoading(false);
    }
  }, [id, isEdit]);
  useEffect(() => {
    void loadPrompt();
  }, [loadPrompt]);
  const handleSaveDraft = async () => {
    const validation = promptSchema.safeParse(formData);
    if (!validation.success) {
      setError(validation.error.issues[0]?.message || '请检查 Prompt 配置');
      return;
    }
    try {
      setSaving(true);
      setError(null);
      if (isEdit) {
        await apiPromptService.updatePrompt(Number(id), formData);
      } else {
        await apiPromptService.createPrompt(formData);
      }
      navigate('/prompts');
    } catch {
      setError('保存失败，请重试');
    } finally {
      setSaving(false);
    }
  };
  const handlePublish = async () => {
    const validation = promptSchema.safeParse(formData);
    if (!validation.success) {
      setError(validation.error.issues[0]?.message || '请检查 Prompt 配置');
      return;
    }
    try {
      setSaving(true);
      setError(null);
      let targetId = Number(id);
      if (!isEdit) {
        const created = await apiPromptService.createPrompt(formData);
        targetId = created.id;
      } else {
        await apiPromptService.updatePrompt(targetId, formData);
      }
      await apiPromptService.publishPrompt(targetId, changelog || undefined);
      navigate('/prompts');
    } catch {
      setError('发布失败，请重试');
    } finally {
      setSaving(false);
      setPublishDialogOpen(false);
    }
  };
  const addTag = () => {
    const tag = newTag.trim();
    if (tag && !formData.tags.includes(tag)) {
      setFormData((f) => ({ ...f, tags: [...f.tags, tag] }));
      setNewTag('');
    }
  };
  const removeTag = (tag: string) =>
    setFormData((f) => ({ ...f, tags: f.tags.filter((t) => t !== tag) }));
  const addVariable = () => {
    if (!newVar.name.trim() || !newVar.description.trim()) return;
    if (formData.variables.some((v) => v.name === newVar.name)) {
      setError(`变量名 "${newVar.name}" 已存在`);
      return;
    }
    setFormData((f) => ({ ...f, variables: [...f.variables, { ...newVar }] }));
    setNewVar({ name: '', type: 'string', description: '', required: true });
  };
  const removeVariable = (name: string) =>
    setFormData((f) => ({ ...f, variables: f.variables.filter((v) => v.name !== name) }));
  const previewContent = formData.content.replace(/\{\{(\w+)\}\}/g, (_, key) => {
    if (testValues[key]) return testValues[key];
    const v = formData.variables.find((v) => v.name === key);
    return v?.default_value ?? `[${key}]`;
  });

  return {
    id,
    navigate,
    isEdit,
    pageLoading,
    setPageLoading,
    saving,
    setSaving,
    error,
    setError,
    formData,
    setFormData,
    newTag,
    setNewTag,
    newVar,
    setNewVar,
    publishDialogOpen,
    setPublishDialogOpen,
    changelog,
    setChangelog,
    testValues,
    setTestValues,
    loadPrompt,
    handleSaveDraft,
    handlePublish,
    addTag,
    removeTag,
    addVariable,
    removeVariable,
    previewContent,
  };
}
