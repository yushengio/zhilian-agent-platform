import ListState from '@/components/ListState';
import Pagination from '@/components/Pagination';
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
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useLoadError } from '@/hooks/loadError';
import { usePermission } from '@/hooks/usePermission';
import type { AgentRead } from '@/services/api/agent';
import { apiAgentService } from '@/services/api/agent';
import { Activity, Bot, Pause, Play, Plus, Search, Settings, Trash2 } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';

const PAGE_SIZE = 5;

export default function AgentList() {
  const reportLoadError = useLoadError();
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState('');
  const canCreate = usePermission('agent:create');
  const canUpdate = usePermission('agent:update');
  const canDelete = usePermission('agent:delete');
  const canStart = usePermission('agent:start');
  const canStop = usePermission('agent:stop');
  const navigate = useNavigate();
  const [agents, setAgents] = useState<AgentRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [agentToDelete, setAgentToDelete] = useState<number | null>(null);

  useEffect(() => {
    setPage(1);
  }, [searchQuery]);
  const loadAgents = useCallback(async () => {
    try {
      setLoading(true);
      const res = await apiAgentService.getAgents({
        page,
        page_size: PAGE_SIZE,
        keyword: searchQuery || undefined,
      });
      setLoadError(false);
      setAgents(res.items);
      setTotal(res.total);
    } catch {
      setLoadError(true);
      reportLoadError();
    } finally {
      setLoading(false);
    }
  }, [page, reportLoadError, searchQuery]);
  useEffect(() => {
    void loadAgents();
  }, [loadAgents]);

  const handleToggleStatus = async (agent: AgentRead) => {
    try {
      if (agent.status === 'active') {
        await apiAgentService.stopAgent(agent.id);
      } else {
        await apiAgentService.startAgent(agent.id);
      }
      loadAgents();
    } catch {
      void 0;
    }
  };

  const handleDelete = async () => {
    if (!agentToDelete || deleting) return;
    setDeleting(true);
    try {
      await apiAgentService.deleteAgent(agentToDelete, deleteError.includes('关联告警规则'));
      setDeleteDialogOpen(false);
      setDeleteError('');
      loadAgents();
    } catch (error) {
      setDeleteError(error instanceof Error ? error.message : '删除失败');
    } finally {
      setDeleting(false);
    }
  };

  const getStatusBadge = (status: string) => {
    const map: Record<
      string,
      { label: string; variant: 'default' | 'secondary' | 'destructive' | 'outline' }
    > = {
      active: { label: '运行中', variant: 'default' },
      inactive: { label: '已停止', variant: 'secondary' },
      error: { label: '错误', variant: 'destructive' },
      draft: { label: '草稿', variant: 'outline' },
    };
    const cfg = map[status] || map.draft;
    return <Badge variant={cfg.variant}>{cfg.label}</Badge>;
  };

  const getTypeLabel = (type: string) => {
    const labels: Record<string, string> = {
      conversation: '对话型',
      tool: '工具型',
      analysis: '分析型',
      creative: '创作型',
      workflow: '工作流',
    };
    return labels[type] || type;
  };

  const activeCount = agents.filter((a) => a.status === 'active').length;

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-3xl font-bold tracking-tight">Agent管理</h2>
          <p className="text-muted-foreground">创建和管理智能Agent</p>
        </div>
        {canCreate && (
          <Button onClick={() => navigate('/agents/create')}>
            <Plus className="mr-2 h-4 w-4" />
            新建Agent
          </Button>
        )}
      </div>

      <div className="grid gap-4 md:grid-cols-3">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">总Agent数</CardTitle>
            <Bot className="h-4 w-4 text-muted-foreground" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{total}</div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">运行中</CardTitle>
            <Activity className="h-4 w-4 text-green-600" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-green-600">{activeCount}</div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">总执行次数(7天)</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {agents.reduce((acc, a) => acc + a.call_count_7d, 0).toLocaleString()}
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle>Agent列表</CardTitle>
            <div className="relative w-64">
              <Search className="absolute left-2 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input
                placeholder="搜索Agent..."
                className="pl-8"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>名称</TableHead>
                <TableHead>类型</TableHead>
                <TableHead>状态</TableHead>
                <TableHead>成功率</TableHead>
                <TableHead>调用量(7天)</TableHead>
                <TableHead>版本</TableHead>
                <TableHead className="text-right">操作</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {loading ? (
                <ListState state="loading" columnCount={7} />
              ) : loadError ? (
                <ListState state="error" columnCount={7} onRetry={() => void loadAgents()} />
              ) : agents.length === 0 ? (
                <ListState
                  state="empty"
                  columnCount={7}
                  emptyMessage="还没有 Agent，可以先创建一个。"
                  onCreate={() => navigate('/agents/create')}
                />
              ) : (
                agents.map((agent) => (
                  <TableRow
                    key={agent.id}
                    className="cursor-pointer hover:bg-muted/50"
                    onClick={() => navigate(`/agents/${agent.id}`)}
                  >
                    <TableCell>
                      <div>
                        <div className="font-medium">{agent.name}</div>
                        <div className="text-sm text-muted-foreground">{agent.description}</div>
                      </div>
                    </TableCell>
                    <TableCell>{getTypeLabel(agent.type)}</TableCell>
                    <TableCell>{getStatusBadge(agent.status)}</TableCell>
                    <TableCell>
                      <span className="font-medium text-green-600">
                        {agent.success_rate.toFixed(1)}%
                      </span>
                    </TableCell>
                    <TableCell>{agent.call_count_7d.toLocaleString()}</TableCell>
                    <TableCell>{agent.version}</TableCell>
                    <TableCell className="text-right" onClick={(e) => e.stopPropagation()}>
                      <div className="flex justify-end gap-2">
                        {(agent.status === 'active' ? canStop : canStart) && (
                          <Button
                            variant="ghost"
                            size="icon"
                            onClick={() => handleToggleStatus(agent)}
                          >
                            {agent.status === 'active' ? (
                              <Pause className="h-4 w-4" />
                            ) : (
                              <Play className="h-4 w-4" />
                            )}
                          </Button>
                        )}
                        {canUpdate && (
                          <Button
                            variant="ghost"
                            size="icon"
                            onClick={() => navigate(`/agents/${agent.id}/edit`)}
                          >
                            <Settings className="h-4 w-4" />
                          </Button>
                        )}
                        {canDelete && (
                          <Button
                            variant="ghost"
                            size="icon"
                            onClick={() => {
                              setDeleteError('');
                              setAgentToDelete(agent.id);
                              setDeleteDialogOpen(true);
                            }}
                          >
                            <Trash2 className="h-4 w-4 text-destructive" />
                          </Button>
                        )}
                      </div>
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
          <Pagination page={page} total={total} pageSize={PAGE_SIZE} onChange={setPage} />
        </CardContent>
      </Card>

      <AlertDialog
        open={deleteDialogOpen}
        onOpenChange={(open) => {
          if (!deleting) setDeleteDialogOpen(open);
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>确认删除</AlertDialogTitle>
            <AlertDialogDescription>
              {deleteError || <>确定要删除这个Agent吗？此操作无法撤销。</>}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={deleting}>取消</AlertDialogCancel>
            <AlertDialogAction
              disabled={deleting}
              onClick={(event) => {
                event.preventDefault();
                void handleDelete();
              }}
              className="bg-red-600 text-white hover:bg-red-700"
            >
              {deleteError.includes('关联告警规则') ? '确认一并删除' : '删除'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
