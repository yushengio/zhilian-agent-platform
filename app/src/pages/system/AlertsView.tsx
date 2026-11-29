import PermissionButton from '@/components/PermissionButton';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import Pagination from '@/components/Pagination';
import AlertRulesPanel from './AlertRulesPanel';
import useAlerts from './useAlerts';
export default function AlertsView({ vm }: { vm: ReturnType<typeof useAlerts> }) {
  const { events, eventPage, eventTotal, changeEventPage, acknowledge, resolve } = vm;
  return (
    <div className="space-y-6 p-6">
      <div>
        <h1 className="text-3xl font-bold">告警规则</h1>
        <p className="text-muted-foreground">
          后台每 5 分钟评估启用规则；通知渠道可在后续扩展邮件或企业微信。
        </p>
      </div>
      <Tabs defaultValue="events">
        <TabsList>
          <TabsTrigger value="events">告警事件</TabsTrigger>
          <TabsTrigger value="rules">告警规则</TabsTrigger>
        </TabsList>
        <TabsContent value="events">
          <div className="grid gap-3">
            {events.map((item) => (
              <Card key={item.id}>
                <CardHeader>
                  <div className="flex justify-between">
                    <CardTitle className="text-base">{item.rule_name}</CardTitle>
                    <Badge>
                      {item.severity} · {item.status}
                    </Badge>
                  </div>
                </CardHeader>
                <CardContent>
                  <p>{item.message}</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {new Date(item.created_at).toLocaleString('zh-CN')}
                  </p>
                  <div className="mt-3 flex gap-2">
                    {item.status === 'firing' && (
                      <PermissionButton
                        code="alert:manage"
                        size="sm"
                        onClick={() => void acknowledge(item.id)}
                      >
                        确认
                      </PermissionButton>
                    )}
                    {item.status !== 'resolved' && (
                      <PermissionButton
                        code="alert:manage"
                        size="sm"
                        variant="outline"
                        onClick={() => void resolve(item.id)}
                      >
                        解决
                      </PermissionButton>
                    )}
                  </div>
                </CardContent>
              </Card>
            ))}
            {events.length === 0 && (
              <p className="p-8 text-center text-muted-foreground">暂无告警事件</p>
            )}
            <Pagination
              page={eventPage}
              total={eventTotal}
              pageSize={20}
              onChange={changeEventPage}
            />
          </div>
        </TabsContent>
        <AlertRulesPanel vm={vm} />
      </Tabs>
    </div>
  );
}
