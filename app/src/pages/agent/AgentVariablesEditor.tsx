import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import type { PromptVariableSchema } from '@/services/api/prompt';

export default function AgentVariablesEditor({
  variables,
  onChange,
}: {
  variables: PromptVariableSchema[];
  onChange: (value: PromptVariableSchema[]) => void;
}) {
  const update = (index: number, patch: Partial<PromptVariableSchema>) =>
    onChange(variables.map((v, i) => (i === index ? { ...v, ...patch } : v)));
  return (
    <div className="space-y-3 rounded border p-3">
      <p className="text-sm font-medium">Agent 变量定义（最多 20 个）</p>
      <p className="text-xs text-muted-foreground">模板变量复制后可独立编辑；发布时随版本冻结。</p>
      {variables.map((v, i) => (
        <div className="grid grid-cols-2 gap-2 rounded border p-2" key={i}>
          <Input
            aria-label={`变量名 ${i + 1}`}
            placeholder="变量名"
            value={v.name}
            onChange={(e) => update(i, { name: e.target.value })}
          />
          <select
            className="rounded border bg-background p-2 text-sm"
            aria-label={`变量类型 ${i + 1}`}
            value={v.type}
            onChange={(e) => update(i, { type: e.target.value })}
          >
            {['string', 'text', 'number', 'boolean'].map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
          <Input
            aria-label={`变量描述 ${i + 1}`}
            placeholder="描述"
            value={v.description}
            onChange={(e) => update(i, { description: e.target.value })}
          />
          <Input
            aria-label={`变量默认值 ${i + 1}`}
            maxLength={2000}
            placeholder="默认值（留空表示无）"
            value={v.default_value ?? ''}
            onChange={(e) => update(i, { default_value: e.target.value || null })}
          />
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={v.required}
              onChange={(e) => update(i, { required: e.target.checked })}
            />
            必填
          </label>
          <Button
            type="button"
            variant="outline"
            onClick={() => onChange(variables.filter((_, n) => n !== i))}
          >
            删除变量 {i + 1}
          </Button>
        </div>
      ))}
      <Button
        type="button"
        variant="outline"
        disabled={variables.length >= 20}
        onClick={() =>
          onChange([
            ...variables,
            { name: '', type: 'string', description: '', required: true, default_value: null },
          ])
        }
      >
        添加变量
      </Button>
    </div>
  );
}
