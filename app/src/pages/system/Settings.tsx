import PermissionButton from '@/components/PermissionButton';
import { useEffect, useState } from 'react';
import { Save } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { apiSystemService } from '@/services/api/system';
import type { SettingValue } from '@/services/types/system';

export default function SystemSettings() {
  const [settings, setSettings] = useState<Record<string, SettingValue>>({});
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    void apiSystemService
      .getSettings()
      .then(setSettings)
      .catch((e) => console.error('加载系统配置失败', e))
      .finally(() => setLoading(false));
  }, []);
  const update = (key: string, value: unknown) =>
    setSettings((current) => ({ ...current, [key]: { ...current[key], value } }));
  const save = async () => {
    try {
      await apiSystemService.updateSettings(
        Object.fromEntries(Object.entries(settings).map(([key, item]) => [key, item.value])),
      );
      alert('配置已保存并立即生效');
    } catch (e) {
      alert(e instanceof Error ? e.message : '保存失败');
    }
  };
  if (loading) return <div className="p-6">加载中...</div>;
  return (
    <div className="space-y-6 p-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold">系统配置</h1>
          <p className="text-muted-foreground">
            只管理允许动态修改的应用配置，基础设施密钥仍由环境变量管理
          </p>
        </div>
        <PermissionButton code="system:config" onClick={save}>
          <Save className="mr-2 h-4 w-4" />
          保存设置
        </PermissionButton>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        {Object.entries(settings).map(([key, item]) => (
          <Card key={key}>
            <CardHeader>
              <CardTitle className="text-base">{item.description}</CardTitle>
            </CardHeader>
            <CardContent>
              <label className="mb-2 block font-mono text-xs text-muted-foreground">{key}</label>
              <Input
                type={item.type === 'string' ? 'text' : 'number'}
                min={item.minimum}
                max={item.maximum}
                value={item.value === null ? '' : String(item.value)}
                onChange={(e) =>
                  update(
                    key,
                    item.type === 'string'
                      ? e.target.value
                      : item.type === 'integer' || item.type === 'integer_or_null'
                        ? e.target.value === ''
                          ? null
                          : Number.parseInt(e.target.value, 10)
                        : Number(e.target.value),
                  )
                }
              />
              <p className="mt-2 text-xs text-muted-foreground">
                默认值：{String(item.default ?? '未设置')}
              </p>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
