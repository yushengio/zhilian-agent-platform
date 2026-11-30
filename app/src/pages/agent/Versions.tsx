import PermissionButton from '@/components/PermissionButton';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useLoadError } from '@/hooks/loadError';
import { useConfirm } from '@/hooks/useConfirm';
import type { AgentVersionRead } from '@/services/api/agent';
import { apiAgentService } from '@/services/api/agent';
import { ArrowLeft, RotateCcw } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';

export default function AgentVersions() {
  const reportLoadError = useLoadError();
  const { confirm } = useConfirm();
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [versions, setVersions] = useState<AgentVersionRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [rolling, setRolling] = useState<number | null>(null);

  const loadVersions = useCallback(async () => {
    if (!id) return;
    try {
      setLoading(true);
      const data = await apiAgentService.getAgentVersions(Number(id));
      setVersions(data);
    } catch {
      reportLoadError();
    } finally {
      setLoading(false);
    }
  }, [id, reportLoadError]);
  useEffect(() => {
    void loadVersions();
  }, [loadVersions]);

  const handleRollback = async (version: string, versionId: number) => {
    if (!(await confirm(`确认回滚到版本 ${version}？`))) return;
    try {
      setRolling(versionId);
      await apiAgentService.rollbackAgent(Number(id), versionId);
      await loadVersions();
    } catch {
      void 0;
    } finally {
      setRolling(null);
    }
  };

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center gap-4">
        <Button variant="ghost" size="sm" onClick={() => navigate(`/agents/${id}`)}>
          <ArrowLeft className="h-4 w-4 mr-2" />
          返回
        </Button>
        <div>
          <h1 className="text-2xl font-bold">版本管理</h1>
          <p className="text-muted-foreground">Agent版本历史记录</p>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>版本列表</CardTitle>
        </CardHeader>
        <CardContent>
          {loading ? (
            <p className="text-muted-foreground">加载中...</p>
          ) : versions.length === 0 ? (
            <p className="text-muted-foreground">暂无版本记录</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>版本</TableHead>
                  <TableHead>发布时间</TableHead>
                  <TableHead>发布人</TableHead>
                  <TableHead>状态</TableHead>
                  <TableHead>变更说明</TableHead>
                  <TableHead>操作</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {versions.map((v) => (
                  <TableRow key={v.id}>
                    <TableCell className="font-medium">{v.version}</TableCell>
                    <TableCell>
                      {v.published_at ? new Date(v.published_at).toLocaleString('zh-CN') : '-'}
                    </TableCell>
                    <TableCell>{v.published_by ?? '-'}</TableCell>
                    <TableCell>
                      {v.is_current ? (
                        <Badge>当前版本</Badge>
                      ) : (
                        <Badge variant="outline">历史版本</Badge>
                      )}
                    </TableCell>
                    <TableCell>
                      {v.changelog ?? '-'}
                      <p className="text-xs text-muted-foreground">
                        模型：{v.model_id ? `#${v.model_id}` : '默认模型'}
                        {v.model_selection_source !== 'published' &&
                          '（历史模型选择未知，兼容采用冻结时的关联）'}
                      </p>
                    </TableCell>
                    <TableCell>
                      {!v.is_current && (
                        <PermissionButton
                          code="agent:rollback"
                          variant="ghost"
                          size="sm"
                          disabled={rolling === v.id}
                          onClick={() => handleRollback(v.version, v.id)}
                        >
                          <RotateCcw className="h-4 w-4 mr-1" />
                          {rolling === v.id ? '回滚中...' : '回滚'}
                        </PermissionButton>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
