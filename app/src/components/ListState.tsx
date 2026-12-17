import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { TableCell, TableRow } from '@/components/ui/table';

type ListStateProps = {
  state: 'loading' | 'empty' | 'error';
  emptyMessage?: string;
  onRetry?: () => void;
  onCreate?: () => void;
  columnCount?: number;
};

export default function ListState({
  state,
  emptyMessage = '暂时没有数据',
  onRetry,
  onCreate,
  columnCount,
}: ListStateProps) {
  const content =
    state === 'loading' ? (
      <div className="space-y-3 p-4" aria-label="正在加载">
        <Skeleton className="h-8 w-full" />
        <Skeleton className="h-8 w-full" />
        <Skeleton className="h-8 w-2/3" />
      </div>
    ) : state === 'error' ? (
      <div className="p-8 text-center">
        <p className="text-destructive">加载失败，请检查网络连接和后端服务。</p>
        <Button className="mt-3" variant="outline" onClick={onRetry}>
          重试
        </Button>
      </div>
    ) : (
      <div className="p-8 text-center">
        <p className="text-muted-foreground">{emptyMessage}</p>
        {onCreate && (
          <Button className="mt-3" onClick={onCreate}>
            新建
          </Button>
        )}
      </div>
    );
  if (columnCount)
    return (
      <TableRow>
        <TableCell colSpan={columnCount} className="p-0">
          {content}
        </TableCell>
      </TableRow>
    );
  return content;
}
