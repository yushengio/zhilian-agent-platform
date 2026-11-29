export interface Model {
  id: string;
  name: string;
  modelId: string;
  providerId: string;
  providerName: string;
  capabilities: ModelCapability[];
  contextLength: number;
  status: 'available' | 'unavailable' | 'rate_limited';
  inputPrice: number;
  outputPrice: number;
  currency: string;
  callCount7d: number;
  tokenUsage7d: number;
  isDefault: boolean;
  createdAt: string;
  updatedAt: string;
}

export type ModelCapability =
  'function_call' | 'vision' | 'long_context' | 'embedding' | 'streaming';

export const MODEL_CURRENCIES = [
  'CNY',
  'USD',
  'EUR',
  'GBP',
  'JPY',
  'HKD',
  'AUD',
  'CAD',
  'CHF',
  'SGD',
] as const;
export function isModelCurrency(value: string): boolean {
  return MODEL_CURRENCIES.some((currency) => currency === value);
}

export interface ModelProvider {
  id: string;
  name: string;
  // 响应保留历史类型，新建和迁移只使用 SupportedProviderType。
  type: string;
  status: 'connected' | 'disconnected' | 'error';
  endpoint: string;
  modelCount: number;
  createdAt: string;
  updatedAt: string;
}
export const SUPPORTED_PROVIDER_TYPES = [
  'openai',
  'deepseek',
  'aliyun',
  'local',
  'custom',
] as const;
export type SupportedProviderType = (typeof SUPPORTED_PROVIDER_TYPES)[number];
export function isSupportedProviderType(value: string): value is SupportedProviderType {
  return SUPPORTED_PROVIDER_TYPES.some((type) => type === value);
}
