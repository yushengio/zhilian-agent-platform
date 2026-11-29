import Pagination from '@/components/Pagination';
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
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader } from '@/components/ui/card';
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Loader2, TestTube, Upload } from 'lucide-react';
import KnowledgeDocumentsPanel from './KnowledgeDocumentsPanel';
import KnowledgeOverview from './KnowledgeOverview';
import KnowledgeSettingsPanel from './KnowledgeSettingsPanel';
import useKnowledgeDetail from './useKnowledgeDetail';
const PAGE_SIZE = 5;
export default function KnowledgeDetail() {
  const vm = useKnowledgeDetail();
  const {
    kb,
    navigate,
    kbId,
    handleUpload,
    uploading,
    setDeleteDialogOpen,
    segDrawerOpen,
    setSegDrawerOpen,
    segDoc,
    segLoading,
    segments,
    segPage,
    segTotal,
    setSegPage,
    deleteDialogOpen,
    handleDelete,
  } = vm;
  if (!kb)
    return (
      <div className="flex items-center justify-center h-full">
        <Loader2 className="h-6 w-6 animate-spin" />
      </div>
    );
  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-6 py-4 border-b bg-white shrink-0">
        <div>
          <h1 className="text-xl font-bold">{kb.name}</h1>
          <p className="text-xs text-muted-foreground">{kb.description}</p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => navigate(`/knowledge/${kbId}/test`)}>
            <TestTube className="h-4 w-4 mr-1" />
            检索测试
          </Button>
          <input
            id="doc-upload"
            type="file"
            multiple
            accept=".pdf,.docx,.md,.txt,.html,.csv"
            onChange={handleUpload}
            className="hidden"
          />
          <PermissionButton
            code="knowledge:update"
            size="sm"
            disabled={uploading}
            onClick={() => document.getElementById('doc-upload')?.click()}
          >
            {uploading ? (
              <Loader2 className="h-4 w-4 mr-1 animate-spin" />
            ) : (
              <Upload className="h-4 w-4 mr-1" />
            )}
            {uploading ? '上传中...' : '上传文档'}
          </PermissionButton>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex-1 overflow-hidden flex flex-col">
        <Tabs defaultValue="documents" className="flex flex-col h-full">
          <TabsList className="mx-6 mt-4 w-fit shrink-0">
            <TabsTrigger value="documents">文档管理</TabsTrigger>
            <TabsTrigger value="overview">概览</TabsTrigger>
            <TabsTrigger value="config">配置</TabsTrigger>
          </TabsList>

          {/* 文档管理 */}
          <KnowledgeDocumentsPanel vm={vm} />

          {/* 概览 */}
          <KnowledgeOverview vm={vm} />

          {/* 配置 */}
          <KnowledgeSettingsPanel vm={vm} />
        </Tabs>
      </div>

      {/* 分段预览抽屉 */}
      <Sheet open={segDrawerOpen} onOpenChange={setSegDrawerOpen}>
        <SheetContent className="w-[600px] sm:max-w-[600px] flex flex-col">
          <SheetHeader>
            <SheetTitle>分段预览 — {segDoc?.file_name}</SheetTitle>
          </SheetHeader>
          <div className="flex-1 overflow-y-auto mt-4 space-y-3">
            {segLoading ? (
              <div className="flex items-center justify-center py-12">
                <Loader2 className="h-6 w-6 animate-spin" />
              </div>
            ) : segments.length === 0 ? (
              <p className="text-center text-muted-foreground py-8">暂无分段数据</p>
            ) : (
              segments.map((seg) => (
                <Card key={seg.id}>
                  <CardHeader className="pb-2">
                    <div className="flex items-center gap-2 text-xs text-muted-foreground">
                      <Badge variant="outline">#{seg.position}</Badge>
                      <span>字数: {seg.word_count}</span>
                      <span>Token: {seg.token_count}</span>
                      <span>命中: {seg.hit_count}次</span>
                    </div>
                  </CardHeader>
                  <CardContent>
                    <p className="text-sm leading-relaxed">{seg.content}</p>
                  </CardContent>
                </Card>
              ))
            )}
          </div>
          <div className="pt-4 border-t">
            <Pagination
              page={segPage}
              total={segTotal}
              pageSize={PAGE_SIZE}
              onChange={(p) => {
                setSegPage(p);
              }}
            />
          </div>
        </SheetContent>
      </Sheet>

      {/* 删除确认 */}
      <AlertDialog open={deleteDialogOpen} onOpenChange={setDeleteDialogOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>确认删除</AlertDialogTitle>
            <AlertDialogDescription>
              确定要删除这个文档吗？此操作不可恢复，文档的所有分段和向量数据都将被删除。
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>取消</AlertDialogCancel>
            <AlertDialogAction
              onClick={handleDelete}
              className="bg-red-600 text-white hover:bg-red-700"
            >
              删除
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
