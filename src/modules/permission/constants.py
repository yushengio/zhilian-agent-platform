"""系统内置权限编码及中文名称。"""

PERMISSIONS = [
    ("user:read", "查看用户"), ("user:create", "创建用户"), ("user:delete", "删除用户"), ("user:assign-role", "分配用户角色"),
    ("role:read", "查看角色"), ("role:create", "创建角色"), ("role:update", "更新角色"), ("role:delete", "删除角色"), ("role:assign-permission", "分配角色权限"),
    ("permission:read", "查看权限"), ("permission:create", "创建权限"), ("permission:update", "更新权限"), ("permission:delete", "删除权限"),
    ("provider:read", "查看供应商"), ("provider:create", "创建供应商"), ("provider:update", "更新供应商"), ("provider:delete", "删除供应商"), ("provider:test", "测试供应商"),
    ("model:read", "查看模型"), ("model:create", "创建模型"), ("model:update", "更新模型"), ("model:delete", "删除模型"),
    ("model:test", "测试模型"),
    ("prompt:read", "查看提示词"), ("prompt:create", "创建提示词"), ("prompt:update", "更新提示词"), ("prompt:delete", "删除提示词"), ("prompt:publish", "发布提示词"), ("prompt:rollback", "回滚提示词"),
    ("knowledge:read", "查看知识库"), ("knowledge:create", "创建知识库"), ("knowledge:update", "更新知识库"), ("knowledge:delete", "删除知识库"),
    ("tool:read", "查看工具"), ("tool:create", "创建工具"), ("tool:update", "更新工具"), ("tool:delete", "删除工具"), ("tool:toggle", "启用或禁用工具"), ("tool:test", "测试工具"),
    ("agent:read", "查看Agent"), ("agent:create", "创建Agent"), ("agent:update", "更新Agent"), ("agent:delete", "删除Agent"), ("agent:start", "启动Agent"), ("agent:stop", "停止Agent"), ("agent:publish", "发布Agent"), ("agent:rollback", "回滚Agent"), ("agent:debug", "调试Agent"),
    ("conversation:read", "查看对话"), ("conversation:annotate", "标注对话"), ("conversation:export", "导出对话"), ("analytics:read", "查看数据统计"),
    ("apikey:read", "查看 API Key"), ("apikey:create", "创建 API Key"), ("apikey:update", "更新 API Key"), ("apikey:delete", "删除 API Key"),
    ("audit:read", "查看审计日志"), ("alert:read", "查看告警"), ("alert:manage", "管理告警规则"), ("system:read", "查看系统配置"), ("system:config", "修改系统配置"), ("user:update", "更新用户"),
]
