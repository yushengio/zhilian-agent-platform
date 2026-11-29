import PermissionButton from '@/components/PermissionButton';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { TabsContent } from '@/components/ui/tabs';
import { apiSystemService } from '@/services/api/system';
import { Play, Trash2 } from 'lucide-react';
import AlertRuleForm from './AlertRuleForm';
import useAlerts from './useAlerts';
export default function AlertRulesPanel({ vm }: { vm: ReturnType<typeof useAlerts> }) {
  const { rules, test, runTest, toggleRule, load } = vm;
  return (
    <TabsContent value="rules" className="space-y-4">
      <AlertRuleForm vm={vm} />
      <Card>
        <CardHeader>
          <CardTitle>已配置规则</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {rules.map((item) => (
            <div
              className="flex flex-wrap items-center justify-between gap-2 border-b pb-3"
              key={item.id}
            >
              <div>
                <div className="font-medium">{item.name}</div>
                <div className="text-sm text-muted-foreground">
                  {item.metric} {item.operator} {item.threshold} · {item.window_minutes} 分钟 · 至少{' '}
                  {item.min_samples} 个样本 · {item.enabled ? '启用' : '停用'}
                </div>
                {test[item.id] && <p className="text-xs">{test[item.id]}</p>}
              </div>
              <div className="flex gap-2">
                <PermissionButton
                  code="alert:manage"
                  size="sm"
                  variant="outline"
                  onClick={() => void runTest(item.id)}
                >
                  <Play className="mr-1 h-3 w-3" />
                  测试
                </PermissionButton>
                <PermissionButton
                  code="alert:manage"
                  size="sm"
                  variant="outline"
                  onClick={() => void toggleRule(item)}
                >
                  {item.enabled ? '停用' : '启用'}
                </PermissionButton>
                <PermissionButton
                  code="alert:manage"
                  size="sm"
                  variant="destructive"
                  onClick={() => void apiSystemService.deleteAlertRule(item.id).then(load)}
                >
                  <Trash2 className="h-3 w-3" />
                </PermissionButton>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>
    </TabsContent>
  );
}
