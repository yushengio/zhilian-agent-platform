import Pagination from '@/components/Pagination';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useLoadError } from '@/hooks/loadError';
import { conversationService } from '@/services/conversation';
import { formatCosts } from '@/services/types/analytics';
import type { Conversation, ConversationFilters } from '@/services/types/conversation';
import { Download, Eye, Search } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';

const PAGE_SIZE = 20;
function download(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export default function ConversationList() {
  const reportLoadError = useLoadError();
  const navigate = useNavigate();
  const [items, setItems] = useState<Conversation[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [keyword, setKeyword] = useState('');
  const [status, setStatus] = useState('all');
  const [satisfaction, setSatisfaction] = useState('all');
  const [tag, setTag] = useState('all');
  const [agentId, setAgentId] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [tags, setTags] = useState<Array<{ tag: string; count: number }>>([]);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    conversationService
      .getTags()
      .then(setTags)
      .catch(() => undefined);
  }, []);
  useEffect(() => {
    let active = true;
    const filters: ConversationFilters = {
      page,
      page_size: PAGE_SIZE,
      keyword: keyword || undefined,
      status: status === 'all' ? undefined : (status as ConversationFilters['status']),
      satisfaction:
        satisfaction === 'all' ? undefined : (satisfaction as ConversationFilters['satisfaction']),
      tag: tag === 'all' ? undefined : tag,
      agent_id: agentId ? Number(agentId) : undefined,
      start_date: startDate || undefined,
      end_date: endDate || undefined,
    };
    conversationService
      .getConversations(filters)
      .then((result) => {
        if (active) {
          setItems(result.items);
          setTotal(result.total);
        }
      })
      .catch(() => reportLoadError())
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [page, keyword, status, satisfaction, tag, agentId, startDate, endDate, reportLoadError]);
  const onExport = async () => {
    try {
      const result = await conversationService.exportCsv({
        keyword: keyword || undefined,
        status: status === 'all' ? undefined : (status as ConversationFilters['status']),
        satisfaction:
          satisfaction === 'all'
            ? undefined
            : (satisfaction as ConversationFilters['satisfaction']),
        tag: tag === 'all' ? undefined : tag,
        agent_id: agentId ? Number(agentId) : undefined,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
      });
      download(result.blob, result.filename);
    } catch {
      void 0;
    }
  };
  return (
    <div className="space-y-6 p-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-3xl font-bold">对话日志</h1>
          <p className="mt-1 text-muted-foreground">按条件查看对话、反馈与执行链路</p>
        </div>
        <Button variant="outline" onClick={onExport}>
          <Download className="mr-2 h-4 w-4" />
          批量导出 CSV
        </Button>
      </div>
      <Card>
        <CardHeader>
          <div className="grid gap-3 md:grid-cols-4 lg:grid-cols-7">
            <div className="relative lg:col-span-2">
              <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                className="pl-9"
                placeholder="标题或消息关键词"
                value={keyword}
                onChange={(e) => {
                  setPage(1);
                  setKeyword(e.target.value);
                }}
              />
            </div>
            <Input
              placeholder="Agent ID"
              type="number"
              value={agentId}
              onChange={(e) => {
                setPage(1);
                setAgentId(e.target.value);
              }}
            />
            <Select
              value={status}
              onValueChange={(v) => {
                setPage(1);
                setStatus(v);
              }}
            >
              <SelectTrigger>
                <SelectValue placeholder="状态" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">全部状态</SelectItem>
                <SelectItem value="completed">已完成</SelectItem>
                <SelectItem value="active">进行中</SelectItem>
                <SelectItem value="error">失败</SelectItem>
              </SelectContent>
            </Select>
            <Select
              value={satisfaction}
              onValueChange={(v) => {
                setPage(1);
                setSatisfaction(v);
              }}
            >
              <SelectTrigger>
                <SelectValue placeholder="满意度" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">全部评价</SelectItem>
                <SelectItem value="positive">满意</SelectItem>
                <SelectItem value="negative">不满意</SelectItem>
                <SelectItem value="none">未标注</SelectItem>
              </SelectContent>
            </Select>
            <Select
              value={tag}
              onValueChange={(v) => {
                setPage(1);
                setTag(v);
              }}
            >
              <SelectTrigger>
                <SelectValue placeholder="标签" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">全部标签</SelectItem>
                {tags.map((t) => (
                  <SelectItem key={t.tag} value={t.tag}>
                    {t.tag} ({t.count})
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Input
              aria-label="开始日期"
              type="date"
              value={startDate}
              onChange={(e) => {
                setPage(1);
                setStartDate(e.target.value);
              }}
            />
            <Input
              aria-label="结束日期"
              type="date"
              value={endDate}
              onChange={(e) => {
                setPage(1);
                setEndDate(e.target.value);
              }}
            />
          </div>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>ID / 标题</TableHead>
                <TableHead>Agent</TableHead>
                <TableHead>用户</TableHead>
                <TableHead>消息</TableHead>
                <TableHead>Tokens</TableHead>
                <TableHead>费用</TableHead>
                <TableHead>评价 / 标签</TableHead>
                <TableHead>状态</TableHead>
                <TableHead>最后活动</TableHead>
                <TableHead>操作</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {loading ? (
                <TableRow>
                  <TableCell colSpan={10} className="text-center">
                    加载中...
                  </TableCell>
                </TableRow>
              ) : items.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={10} className="text-center">
                    暂无数据
                  </TableCell>
                </TableRow>
              ) : (
                items.map((item) => (
                  <TableRow key={item.id}>
                    <TableCell>
                      <div className="font-medium">
                        #{item.id} {item.title}
                      </div>
                      <div className="text-xs text-muted-foreground">{item.source}</div>
                    </TableCell>
                    <TableCell>{item.agent_name}</TableCell>
                    <TableCell>{item.user_name || '已删除用户'}</TableCell>
                    <TableCell>{item.message_count}</TableCell>
                    <TableCell>{item.total_tokens.toLocaleString()}</TableCell>
                    <TableCell>
                      {formatCosts(item.costs_by_currency, item.total_cost, item.currency)}
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1">
                        {item.satisfaction && (
                          <Badge
                            variant={item.satisfaction === 'positive' ? 'default' : 'destructive'}
                          >
                            {item.satisfaction === 'positive' ? '满意' : '不满意'}
                          </Badge>
                        )}
                        {item.tags.map((t) => (
                          <Badge key={t} variant="outline">
                            {t}
                          </Badge>
                        ))}
                      </div>
                    </TableCell>
                    <TableCell>
                      <Badge
                        variant={
                          item.status === 'error'
                            ? 'destructive'
                            : item.status === 'active'
                              ? 'secondary'
                              : 'default'
                        }
                      >
                        {item.status === 'error'
                          ? '失败'
                          : item.status === 'active'
                            ? '进行中'
                            : '已完成'}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      {item.last_message_at
                        ? new Date(item.last_message_at).toLocaleString('zh-CN')
                        : '-'}
                    </TableCell>
                    <TableCell>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => navigate(`/conversations/${item.id}`)}
                      >
                        <Eye className="h-4 w-4" />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
          <Pagination page={page} total={total} pageSize={PAGE_SIZE} onChange={setPage} />
        </CardContent>
      </Card>
    </div>
  );
}
