import PermissionButton from '@/components/PermissionButton';
import { Input } from '@/components/ui/input';
import { TableCell, TableRow } from '@/components/ui/table';
import { useConfirm } from '@/hooks/useConfirm';
import { apiSystemService } from '@/services/api/system';
import type { ApiKey } from '@/services/types/system';
import { useState } from 'react';
export default function ApiKeyRow({
  item,
  onSaved,
  names,
}: {
  item: ApiKey;
  onSaved: () => Promise<void>;
  names: Map<number, string>;
}) {
  const [rate, setRate] = useState(item.rate_limit_per_minute);
  const { confirm } = useConfirm();
  const update = async (data: {
    rate_limit_per_minute?: number;
    status?: 'active' | 'disabled';
  }) => {
    try {
      await apiSystemService.updateApiKey(item.id, data);
      await onSaved();
    } catch {
      /* 接口已提示。 */
    }
  };
  const remove = async () => {
    if (!(await confirm('删除后使用此Key的调用将立即失效，确认删除？'))) return;
    try {
      await apiSystemService.deleteApiKey(item.id);
      await onSaved();
    } catch {
      /* 接口已提示。 */
    }
  };
  return (
    <TableRow>
      <TableCell>{item.name}</TableCell>
      <TableCell>{item.key_prefix}…</TableCell>
      <TableCell>
        {item.agent_ids.length
          ? item.agent_ids.map((id) => names.get(id) || `Agent #${id}`).join('、')
          : '全部已启动 Agent'}
      </TableCell>
      <TableCell>
        <Input
          aria-label={`${item.name} 每分钟限额`}
          type="number"
          min={1}
          max={10000}
          value={rate}
          onChange={(e) => setRate(Number(e.target.value))}
        />
        <PermissionButton
          code="apikey:update"
          onClick={() => void update({ rate_limit_per_minute: rate })}
        >
          保存限流
        </PermissionButton>
      </TableCell>
      <TableCell>
        {item.status}
        <PermissionButton
          code="apikey:update"
          disabled={item.status === 'expired'}
          onClick={() => void update({ status: item.status === 'active' ? 'disabled' : 'active' })}
        >
          {item.status === 'active' ? '停用' : '启用'}
        </PermissionButton>
      </TableCell>
      <TableCell>
        {item.expires_at ? new Date(item.expires_at).toLocaleString('zh-CN') : '永不过期'}
      </TableCell>
      <TableCell>{item.usage_count}</TableCell>
      <TableCell>
        <PermissionButton code="apikey:delete" variant="destructive" onClick={() => void remove()}>
          删除
        </PermissionButton>
      </TableCell>
    </TableRow>
  );
}
