import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import type { PromptVariableSchema } from '@/services/api/prompt';

export default function AgentVariableInputs({
  definitions,
  values,
  locked,
  onChange,
  error,
}: {
  definitions: PromptVariableSchema[];
  values: Record<string, string>;
  locked: boolean;
  onChange: (name: string, value: string) => void;
  error: string;
}) {
  if (!definitions.length) return null;
  return (
    <fieldset disabled={locked} className="space-y-2 rounded border p-3">
      <legend className="px-2 text-sm font-medium">
        {locked ? '本会话变量（新开会话可修改）' : '会话变量'}
      </legend>
      <div className="grid grid-cols-2 gap-3">
        {definitions.map((v) => {
          const label = `${v.name}${v.required ? ' *' : ''}`;
          const props = {
            id: `variable-${v.name}`,
            'aria-label': label,
            value: values[v.name] ?? v.default_value ?? '',
            onChange: (
              e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>,
            ) => onChange(v.name, e.target.value),
          };
          return (
            <div key={v.name} className="space-y-1">
              <label htmlFor={props.id} className="text-sm">
                {label}
              </label>
              {v.type === 'boolean' ? (
                <select {...props} className="w-full rounded border bg-background p-2 text-sm">
                  <option value="">请选择</option>
                  <option value="true">true</option>
                  <option value="false">false</option>
                </select>
              ) : v.type === 'text' ? (
                <Textarea {...props} maxLength={2000} />
              ) : (
                <Input
                  {...props}
                  type={v.type === 'number' ? 'number' : 'text'}
                  step="any"
                  maxLength={2000}
                />
              )}
              {v.description && <p className="text-xs text-muted-foreground">{v.description}</p>}
            </div>
          );
        })}
      </div>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
    </fieldset>
  );
}
