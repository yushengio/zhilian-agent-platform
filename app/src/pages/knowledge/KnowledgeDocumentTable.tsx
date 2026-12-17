import PermissionButton from '@/components/PermissionButton';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { Eye, FileText, RefreshCw, Trash2 } from 'lucide-react';
import useKnowledgeDetail from './useKnowledgeDetail';

export default function KnowledgeDocumentTable({
  vm,
}: {
  vm: ReturnType<typeof useKnowledgeDetail>;
}) {
  const {
    documents,
    statusBadge,
    openSegDrawer,
    handleRetry,
    setDocToDelete,
    setDeleteDialogOpen,
  } = vm;
  return (
    <Card>
      <CardContent className="p-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>文件名</TableHead>
              <TableHead>类型</TableHead>
              <TableHead>大小</TableHead>
              <TableHead>分段数</TableHead>
              <TableHead>状态</TableHead>
              <TableHead>上传时间</TableHead>
              <TableHead>操作</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {documents.length === 0 ? (
              <TableRow>
                <TableCell colSpan={7} className="text-center py-8 text-muted-foreground">
                  <FileText className="h-10 w-10 mx-auto mb-2 opacity-20" />
                  暂无文档，点击右上角上传
                </TableCell>
              </TableRow>
            ) : (
              documents.map((doc) => (
                <TableRow key={doc.id}>
                  <TableCell>
                    <div className="flex items-center gap-2">
                      <FileText className="h-4 w-4 text-muted-foreground" />
                      <span className="font-medium">{doc.file_name}</span>
                    </div>
                    {doc.error_message && (
                      <p className="text-xs text-destructive mt-0.5">{doc.error_message}</p>
                    )}
                    {(doc.status === 'pending' || doc.status === 'processing') && (
                      <div className="mt-2 h-1.5 w-40 overflow-hidden rounded bg-muted">
                        <div
                          className="h-full bg-primary transition-all"
                          style={{ width: `${Math.max(0, Math.min(100, doc.progress))}%` }}
                        />
                      </div>
                    )}
                  </TableCell>
                  <TableCell>
                    <Badge variant="outline">{doc.file_type.toUpperCase()}</Badge>
                  </TableCell>
                  <TableCell>{doc.file_size || '-'}</TableCell>
                  <TableCell>{doc.segment_count}</TableCell>
                  <TableCell>{statusBadge(doc.status)}</TableCell>
                  <TableCell className="text-sm text-muted-foreground">
                    {doc.uploaded_at ? new Date(doc.uploaded_at).toLocaleString('zh-CN') : '-'}
                  </TableCell>
                  <TableCell>
                    <div className="flex items-center gap-1">
                      <Button
                        variant="ghost"
                        size="sm"
                        title="查看分段"
                        onClick={() => openSegDrawer(doc)}
                        disabled={doc.status !== 'completed'}
                      >
                        <Eye className="h-4 w-4" />
                      </Button>
                      {doc.status === 'failed' && (
                        <PermissionButton
                          code="knowledge:update"
                          variant="ghost"
                          size="sm"
                          title="重试"
                          onClick={() => handleRetry(doc.id)}
                        >
                          <RefreshCw className="h-4 w-4" />
                        </PermissionButton>
                      )}
                      <PermissionButton
                        code="knowledge:update"
                        variant="ghost"
                        size="sm"
                        title="删除"
                        onClick={() => {
                          setDocToDelete(doc.id);
                          setDeleteDialogOpen(true);
                        }}
                      >
                        <Trash2 className="h-4 w-4" />
                      </PermissionButton>
                    </div>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}
