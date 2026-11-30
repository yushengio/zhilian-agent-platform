export interface User {
  id: string | number;
  username: string;
  name?: string;
  email: string;
  avatar?: string;
  roleId?: string;
  roleName?: string;
  role?: string;
  status?: 'active' | 'disabled';
  department?: string;
  lastLoginAt?: string;
  createdAt?: string;
  updatedAt?: string;
}

export interface Role {
  id: string | number;
  name: string;
  description: string;
  permissions: Permission[] | string[];
  userCount: number;
  isSystem?: boolean;
  displayName?: string;
  createdAt?: string;
  updatedAt?: string;
}

export interface Permission {
  id?: string | number;
  code?: string;
  name?: string;
  description?: string | null;
  module?: string;
  actions?: ('view' | 'create' | 'edit' | 'delete' | 'publish')[];
}

export interface ApiKey {
  id: number;
  name: string;
  key_prefix: string;
  agent_ids: number[];
  status: 'active' | 'disabled' | 'expired';
  rate_limit_per_minute: number;
  usage_count: number;
  last_used_at: string | null;
  expires_at: string | null;
  created_at: string;
}

export interface CreatedApiKey extends ApiKey {
  key: string;
}
export interface BackendAlertRule {
  id: number;
  name: string;
  metric: string;
  scope_agent_id: number | null;
  operator: 'gt' | 'gte' | 'lt' | 'lte';
  threshold: string;
  window_minutes: number;
  min_samples: number;
  severity: 'info' | 'warning' | 'critical';
  enabled: boolean;
  cooldown_minutes: number;
}
export type AlertRuleInput = Omit<BackendAlertRule, 'id' | 'threshold'> & {
  threshold: number | string;
};
export interface BackendAlertEvent {
  id: number;
  rule_id: number | null;
  rule_name: string;
  severity: string;
  metric_value: string;
  threshold: string;
  message: string;
  status: 'firing' | 'acknowledged' | 'resolved';
  created_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
}
export interface SettingValue {
  key: string;
  value: unknown;
  type: string;
  default: unknown;
  description: string;
  minimum?: number;
  maximum?: number;
  min_length?: number;
  max_length?: number;
}

export interface AuditLog {
  id: number;
  user_id: number | null;
  username: string | null;
  action: string;
  module: string;
  resource_id: string | null;
  resource_name: string | null;
  detail: Record<string, unknown> | null;
  ip_address: string | null;
  user_agent?: string | null;
  status: 'success' | 'failure';
  error_message?: string | null;
  created_at: string;
}

export interface AlertRule {
  id: string;
  name: string;
  description: string;
  condition: {
    metric: string;
    operator: 'gt' | 'lt' | 'eq' | 'gte' | 'lte';
    threshold: number;
    duration: number;
  };
  status: 'enabled' | 'disabled';
  createdBy: string;
  createdAt: string;
  updatedAt: string;
}

export interface ActiveAlert {
  id: string;
  ruleId: string;
  ruleName: string;
  level: 'info' | 'warning' | 'error' | 'critical';
  message: string;
  triggeredAt: string;
  duration: string;
  status: 'active' | 'acknowledged' | 'resolved';
}

export interface SystemAlert {
  id: string;
  type: 'error' | 'warning' | 'info';
  title: string;
  message: string;
  source: string;
  severity: 'low' | 'medium' | 'high' | 'critical';
  status: 'active' | 'acknowledged' | 'resolved';
  count: number;
  firstOccurredAt: string;
  lastOccurredAt: string;
  acknowledgedBy: string | null;
  acknowledgedAt?: string;
  resolvedAt?: string;
}

export interface SystemSettings {
  systemName: string;
  systemDescription: string;
  defaultLanguage: string;
  defaultModel: string;
  defaultTemperature: number;
  defaultMaxTokens: number;
  smtpServer: string;
  smtpPort: number;
  senderEmail: string;
}
