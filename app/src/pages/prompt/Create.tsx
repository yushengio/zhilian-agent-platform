import PermissionButton from '@/components/PermissionButton';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ArrowLeft, History, Loader2 } from 'lucide-react';
import PromptEditorLayout from './PromptEditorLayout';
import usePromptEditor from './usePromptEditor';
export default function PromptCreate() {
  const vm = usePromptEditor();
  const {
    navigate,
    isEdit,
    id,
    saving,
    handleSaveDraft,
    setPublishDialogOpen,
    error,
    publishDialogOpen,
    changelog,
    setChangelog,
    handlePublish,
  } = vm;
  if (vm.pageLoading) return <div className="p-6">加载中...</div>;
  return (
    <div className="flex flex-col h-full">
      {/* 顶部栏 */}
      <div className="flex items-center justify-between px-6 py-4 border-b bg-white shrink-0">
        <div className="flex items-center gap-3">
          <Button variant="ghost" size="sm" onClick={() => navigate('/prompts')}>
            <ArrowLeft className="h-4 w-4" />
          </Button>
          <div>
            <h1 className="text-xl font-bold">{isEdit ? '编辑 Prompt' : '创建 Prompt'}</h1>
            <p className="text-xs text-muted-foreground">
              {isEdit ? `ID: ${id} · 修改后需重新发布才能生效` : '配置 Prompt 模板和变量'}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {isEdit && (
            <Button variant="ghost" size="sm" onClick={() => navigate(`/prompts/${id}/versions`)}>
              <History className="h-4 w-4 mr-1" />
              版本历史
            </Button>
          )}
          <Button variant="outline" disabled={saving} onClick={handleSaveDraft}>
            {saving ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
            保存草稿
          </Button>
          <PermissionButton
            code="prompt:publish"
            disabled={saving}
            onClick={() => setPublishDialogOpen(true)}
          >
            发布
          </PermissionButton>
        </div>
      </div>

      {/* 错误提示 */}
      {error && (
        <div className="mx-6 mt-3 px-4 py-2 bg-destructive/10 text-destructive text-sm rounded-md">
          {error}
        </div>
      )}

      {/* 两栏布局 */}
      <PromptEditorLayout vm={vm} />

      {/* 发布确认弹窗 */}
      <AlertDialog open={publishDialogOpen} onOpenChange={setPublishDialogOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>发布 Prompt</AlertDialogTitle>
            <AlertDialogDescription>
              发布后将生成新版本，已关联此 Prompt 的 Agent 将使用新版本内容。
            </AlertDialogDescription>
          </AlertDialogHeader>
          <div className="px-6 pb-2 space-y-1.5">
            <Label>变更说明（可选）</Label>
            <Input
              placeholder="描述本次修改内容，如：优化回复语气"
              value={changelog}
              onChange={(e) => setChangelog(e.target.value)}
            />
          </div>
          <AlertDialogFooter>
            <AlertDialogCancel>取消</AlertDialogCancel>
            <AlertDialogAction onClick={handlePublish} disabled={saving}>
              {saving ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
              确认发布
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
