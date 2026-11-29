import { ArrowDownRight, ArrowUpRight } from 'lucide-react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

interface Props {
  title: string;
  value: string | number;
  unit?: string;
  compare?: number | null;
}
export default function StatCard({ title, value, unit = '', compare }: Props) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-medium">{title}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="text-2xl font-bold">
          {value}
          <span className="ml-1 text-sm font-normal text-muted-foreground">{unit}</span>
        </div>
        {compare !== undefined && (
          <p className="mt-1 flex items-center text-xs text-muted-foreground">
            {compare === null ? (
              '无上期数据'
            ) : (
              <>
                {compare >= 0 ? (
                  <ArrowUpRight className="h-3 w-3 text-red-500" />
                ) : (
                  <ArrowDownRight className="h-3 w-3 text-green-500" />
                )}
                {(compare * 100).toFixed(1)}% 较上期
              </>
            )}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
