import { z } from 'zod';
import { SUPPORTED_PROVIDER_TYPES } from '@/services/types/model';

const email = z.string().email('请输入有效邮箱');
const requiredName = z.string().trim().min(1, '此字段必填').max(200, '最多 200 个字符');

export const loginSchema = z.object({
  username: z.string().min(1, '请输入用户名'),
  password: z.string().min(1, '请输入密码'),
  captcha_code: z.string().length(4, '验证码必须为 4 位'),
});
export const userSchema = z.object({
  username: z.string().trim().min(3).max(50),
  email,
  password: z
    .string()
    .min(8)
    .regex(/[A-Za-z]/)
    .regex(/[0-9]/),
});
export const roleSchema = z.object({
  code: z
    .string()
    .trim()
    .min(2)
    .max(50)
    .regex(/^[a-z][a-z0-9_-]*$/),
  name: requiredName,
  description: z.string().max(500).optional(),
});
export const permissionSchema = z.object({
  code: z.string().regex(/^[a-z][a-z0-9_-]*:[a-z][a-z0-9_-]*$/),
  name: requiredName,
  description: z.string().max(500).optional(),
});
export const providerSchema = z.object({
  name: requiredName,
  type: z.enum(SUPPORTED_PROVIDER_TYPES),
  endpoint: z.string().url(),
  api_key: z.string().optional(),
  description: z.string().max(500).optional(),
});
export const modelSchema = z.object({
  name: requiredName,
  model_id: requiredName,
  provider_id: z.number().int().positive(),
  context_length: z.number().int().positive(),
  input_price: z.number().nonnegative(),
  output_price: z.number().nonnegative(),
});
export const promptSchema = z.object({
  name: requiredName,
  category: requiredName,
  content: z.string().min(1).max(50000),
  tags: z.array(z.string().max(50)),
  variables: z.array(
    z.object({
      name: z.string().regex(/^[A-Za-z_][A-Za-z0-9_]*$/),
      type: z.enum(['string', 'number', 'boolean']),
      description: z.string().max(500),
      required: z.boolean(),
    }),
  ),
});
export const knowledgeSchema = z.object({
  name: requiredName,
  chunk_size: z.number().int().min(100).max(10000),
  chunk_overlap: z.number().int().min(0).max(2000),
  top_k: z.number().int().min(1).max(20),
  similarity_threshold: z.number().min(0).max(1),
});
export const toolSchema = z.object({
  name: requiredName,
  function_name: z
    .string()
    .regex(/^[A-Za-z0-9_-]{1,64}$/, '函数名只允许字母、数字、下划线和连字符，长度为 1 到 64'),
  description: z.string().max(2000),
  parameters: z.record(z.string(), z.unknown()),
});
export const agentSchema = z.object({
  name: requiredName,
  type: requiredName,
  model_id: z.number().int().positive().optional(),
  config: z.object({
    system_prompt: z.string().max(20000),
    prompt_id: z.number().int().positive().nullable(),
    variables: z
      .array(
        z.object({
          name: z.string().regex(/^[A-Za-z_][A-Za-z0-9_]{0,63}$/, '变量名格式无效'),
          type: z.enum(['string', 'number', 'boolean', 'text']),
          description: z.string(),
          default_value: z.string().max(2000).nullable().optional(),
          required: z.boolean(),
        }),
      )
      .max(20)
      .refine((v) => new Set(v.map((item) => item.name)).size === v.length, '变量名不能重复')
      .optional(),
    temperature: z.number().min(0).max(2),
    max_tokens: z.number().int().min(1).max(32768),
    top_p: z.number().min(0).max(1),
    rag_enabled: z.boolean(),
    knowledge_base_ids: z.array(z.number().int().positive()).max(10),
    retrieval_strategy: z.enum(['vector', 'fulltext', 'hybrid']),
    top_k: z.number().int().min(1).max(20),
    similarity_threshold: z.number().min(0).max(1),
    tools_enabled: z.boolean(),
    tool_ids: z.array(z.number().int().positive()).max(20),
    welcome_message: z.string().max(1000),
    suggested_questions: z.array(z.string()).max(5),
    max_turns: z.number().int().min(1).max(100),
    timeout: z.number().int().min(5).max(300),
  }),
});
export const apiKeySchema = z.object({
  name: requiredName,
  agent_ids: z.array(z.number().int().positive()),
  rate_limit_per_minute: z.number().int().min(1).max(10000),
  expires_in_days: z.number().int().min(1).max(3650).nullable(),
});
export const alertRuleSchema = z.object({
  name: requiredName,
  metric: z.enum(['error_rate', 'avg_latency_ms', 'cost_daily', 'dislike_rate', 'document_failed']),
  operator: z.enum(['gt', 'gte', 'lt', 'lte']),
  threshold: z.number(),
  window_minutes: z.number().int().min(5).max(1440),
  min_samples: z.number().int().min(1),
  severity: z.enum(['info', 'warning', 'critical']),
  cooldown_minutes: z.number().int().min(1).max(10080),
});
export const passwordSchema = z.object({
  old_password: z.string().min(1),
  new_password: z
    .string()
    .min(8)
    .regex(/[A-Za-z]/, '至少包含一个字母')
    .regex(/[0-9]/, '至少包含一个数字'),
});

export function getFieldValidationMessage(
  error: unknown,
): { field: string; message: string } | null {
  if (!(error instanceof Error)) return null;
  const match = error.message.match(/参数错误:\s*([a-zA-Z0-9_.]+):\s*(.+)/);
  return match ? { field: match[1], message: match[2] } : null;
}
