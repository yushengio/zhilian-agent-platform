import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { usePermission } from '@/hooks/usePermission';
import { useConfirm } from '@/hooks/useConfirm';
import {
  datasourceService,
  type Datasource,
  type DatasourceWrite,
} from '@/services/api/datasource';
const blank: DatasourceWrite = {
  name: '',
  host: '',
  port: 3306,
  database: '',
  username: '',
  password: '',
  status: 'enabled',
};
export default function Datasources() {
  const canCreate = usePermission('datasource:create');
  const canUpdate = usePermission('datasource:update');
  const canDelete = usePermission('datasource:delete');
  const canTest = usePermission('datasource:test');
  const { confirm } = useConfirm();
  const [items, setItems] = useState<Datasource[]>([]);
  const [page, setPage] = useState(1),
    [total, setTotal] = useState(0),
    [reload, setReload] = useState(0);
  const [form, setForm] = useState<DatasourceWrite>(blank),
    [editing, setEditing] = useState<number | null>(null),
    [open, setOpen] = useState(false);
  const [error, setError] = useState(''),
    [status, setStatus] = useState(''),
    [busy, setBusy] = useState(false);
  const generation = useRef(0),
    operation = useRef<object | null>(null);
  useEffect(() => {
    const version = ++generation.current;
    datasourceService
      .list(page)
      .then((result) => {
        if (generation.current === version) {
          setItems(result.items);
          setTotal(result.total);
        }
      })
      .catch((reason) => {
        if (generation.current === version)
          setError(reason instanceof Error ? reason.message : '加载失败');
      });
    return () => {
      generation.current = version + 1;
      operation.current = null;
    };
  }, [page, reload]);
  const start = (row?: Datasource) => {
    operation.current = null;
    setBusy(false);
    setEditing(row?.id ?? null);
    setForm(
      row
        ? {
            name: row.name,
            host: row.host,
            port: row.port,
            database: row.database,
            username: row.username,
            password: row.password,
            status: row.status,
          }
        : { ...blank },
    );
    setOpen(true);
    setError('');
  };
  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    if (operation.current) return;
    const token = {};
    operation.current = token;
    setBusy(true);
    setError('');
    try {
      if (!form.name.trim() || !form.host.trim() || !form.database.trim() || !form.username.trim())
        throw new Error('请填写名称、主机、数据库和用户名');
      if (!Number.isInteger(form.port) || form.port < 1 || form.port > 65535)
        throw new Error('端口必须为 1–65535');
      if (editing === null) await datasourceService.create(form);
      else await datasourceService.update(editing, form);
      if (operation.current === token) {
        setOpen(false);
        setReload((v) => v + 1);
      }
    } catch (reason) {
      if (operation.current === token)
        setError(reason instanceof Error ? reason.message : '保存失败');
    } finally {
      if (operation.current === token) {
        operation.current = null;
        setBusy(false);
      }
    }
  };
  const run = async (row: Datasource, remove = false) => {
    if (remove && !(await confirm(`删除数据源“${row.name}”？被工具引用时无法删除。`))) return;
    if (operation.current) return;
    const token = {};
    const version = generation.current;
    operation.current = token;
    setBusy(true);
    setError('');
    setStatus('');
    try {
      if (remove) {
        await datasourceService.remove(row.id);
        if (generation.current === version && operation.current === token) setReload((v) => v + 1);
      } else {
        const result = await datasourceService.test(row.id);
        if (generation.current === version && operation.current === token)
          setStatus(result.message);
      }
    } catch (reason) {
      if (generation.current === version && operation.current === token)
        setError(reason instanceof Error ? reason.message : '操作失败');
    } finally {
      if (operation.current === token) {
        operation.current = null;
        setBusy(false);
      }
    }
  };
  return (
    <div className="space-y-5 p-6">
      <div className="flex justify-between">
        <div>
          <h1 className="text-2xl font-bold">工具数据源</h1>
          <p className="text-sm text-muted-foreground">MySQL 只读查询数据源；密码只写不回显。</p>
        </div>
        {canCreate && <Button onClick={() => start()}>创建数据源</Button>}
      </div>
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
      {status && <p role="status">{status}</p>}
      {open && (
        <Card>
          <CardHeader>
            <CardTitle>{editing === null ? '创建数据源' : '编辑数据源'}</CardTitle>
          </CardHeader>
          <CardContent>
            <form className="grid gap-3 md:grid-cols-2" onSubmit={save}>
              {(
                [
                  { key: 'name', label: '名称' },
                  { key: 'host', label: '主机' },
                  { key: 'database', label: '数据库' },
                  { key: 'username', label: '用户名' },
                  { key: 'password', label: '密码' },
                ] as const
              ).map(({ key, label }) => (
                <label className="space-y-1" key={key}>
                  {label}
                  <Input
                    aria-label={label}
                    type={key === 'password' ? 'password' : 'text'}
                    value={form[key]}
                    maxLength={key === 'password' ? 2000 : 253}
                    onChange={(e) => setForm((v) => ({ ...v, [key]: e.target.value }))}
                  />
                </label>
              ))}
              <label>
                端口
                <Input
                  aria-label="端口"
                  type="number"
                  min={1}
                  max={65535}
                  value={form.port}
                  onChange={(e) => setForm((v) => ({ ...v, port: Number(e.target.value) }))}
                />
              </label>
              <label>
                状态
                <select
                  className="ml-3 rounded border p-2"
                  aria-label="数据源状态"
                  value={form.status}
                  onChange={(e) =>
                    setForm((v) => ({
                      ...v,
                      status: e.target.value === 'enabled' ? 'enabled' : 'disabled',
                    }))
                  }
                >
                  <option value="enabled">启用</option>
                  <option value="disabled">禁用</option>
                </select>
              </label>
              <p className="text-xs text-muted-foreground">
                ****** 仅可在连接身份未变化时保留旧密码；主机、端口、数据库或用户名改变需重新填写。
              </p>
              <div className="flex gap-2">
                <Button disabled={busy} type="submit">
                  保存数据源
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => {
                    operation.current = null;
                    setBusy(false);
                    setOpen(false);
                  }}
                >
                  取消
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}
      <div className="overflow-auto rounded border">
        <table className="w-full text-left text-sm">
          <thead>
            <tr>
              {['名称', '地址', '数据库', '用户', '状态', '操作'].map((label) => (
                <th className="p-3" key={label}>
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {items.map((row) => (
              <tr className="border-t" key={row.id}>
                <td className="p-3">{row.name}</td>
                <td>
                  {row.host}:{row.port}
                </td>
                <td>{row.database}</td>
                <td>{row.username}</td>
                <td>{row.status}</td>
                <td className="flex gap-2 p-2">
                  {canUpdate && (
                    <Button
                      variant="outline"
                      aria-label={`编辑 ${row.name}`}
                      onClick={() => start(row)}
                    >
                      编辑
                    </Button>
                  )}
                  {canTest && (
                    <Button
                      disabled={busy}
                      variant="outline"
                      aria-label={`测试 ${row.name}`}
                      onClick={() => void run(row)}
                    >
                      测试连接
                    </Button>
                  )}
                  {canDelete && (
                    <Button
                      disabled={busy}
                      variant="outline"
                      aria-label={`删除 ${row.name}`}
                      onClick={() => void run(row, true)}
                    >
                      删除
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex items-center gap-3">
        <Button
          disabled={page === 1 || busy}
          variant="outline"
          onClick={() => setPage((v) => v - 1)}
        >
          上一页
        </Button>
        <span>
          第 {page} 页 · 共 {total} 条
        </span>
        <Button
          disabled={page * 20 >= total || busy}
          variant="outline"
          onClick={() => setPage((v) => v + 1)}
        >
          下一页
        </Button>
      </div>
    </div>
  );
}
