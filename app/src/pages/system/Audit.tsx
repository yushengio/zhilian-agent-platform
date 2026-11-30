import Pagination from '@/components/Pagination';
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
import { apiSystemService } from '@/services/api/system';
import type { AuditLog } from '@/services/types/system';
import { Download } from 'lucide-react';
import { useEffect, useState } from 'react';

export default function SystemAudit() {
  const reportLoadError = useLoadError();
  const [rows, setRows] = useState<AuditLog[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [module, setModule] = useState('all');
  const [keyword, setKeyword] = useState('');
  useEffect(() => {
    let active = true;
    apiSystemService
      .getAuditLogs({
        page,
        page_size: 20,
        module: module === 'all' ? undefined : module,
        keyword: keyword || undefined,
      })
      .then((result) => {
        if (active) {
          setRows(result.items);
          setTotal(result.total);
        }
      })
      .catch(() => reportLoadError());
    return () => {
      active = false;
    };
  }, [page, module, keyword, reportLoadError]);
  const exportCsv = async () => {
    try {
      const result = await apiSystemService.exportAuditLogs({
        module: module === 'all' ? undefined : module,
        keyword: keyword || undefined,
      });
      const url = URL.createObjectURL(result.blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = result.filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      void 0;
    }
  };
  return (
    <div className="space-y-6 p-6">
      <div className="flex justify-between">
        <div>
          <h1 className="text-3xl font-bold">审计日志</h1>
          <p className="text-muted-foreground">查询关键管理操作</p>
        </div>
        <Button variant="outline" onClick={exportCsv}>
          <Download className="mr-2 h-4 w-4" />
          导出 CSV
        </Button>
      </div>
      <Card>
        <CardHeader>
          <div className="flex gap-3">
            <Input
              placeholder="用户名或资源名称"
              value={keyword}
              onChange={(e) => {
                setPage(1);
                setKeyword(e.target.value);
              }}
            />
            <Select
              value={module}
              onValueChange={(v) => {
                setPage(1);
                setModule(v);
              }}
            >
              <SelectTrigger className="w-48">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">全部模块</SelectItem>
                {[
                  'auth',
                  'user',
                  'role',
                  'permission',
                  'provider',
                  'model',
                  'prompt',
                  'knowledge',
                  'tool',
                  'agent',
                  'apikey',
                  'system',
                  'conversation',
                ].map((x) => (
                  <SelectItem key={x} value={x}>
                    {x}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                {['时间', '用户', '模块', '动作', '资源', 'IP', '状态'].map((x) => (
                  <TableHead key={x}>{x}</TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => (
                <TableRow key={row.id}>
                  <TableCell>{new Date(row.created_at).toLocaleString('zh-CN')}</TableCell>
                  <TableCell>{row.username || 'API Key'}</TableCell>
                  <TableCell>{row.module}</TableCell>
                  <TableCell>{row.action}</TableCell>
                  <TableCell>{row.resource_name || row.resource_id || '-'}</TableCell>
                  <TableCell>{row.ip_address || '-'}</TableCell>
                  <TableCell>{row.status}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <Pagination page={page} total={total} pageSize={20} onChange={setPage} />
        </CardContent>
      </Card>
    </div>
  );
}
