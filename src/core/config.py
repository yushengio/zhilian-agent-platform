# 读取环境变量
import os
from functools import lru_cache

from pydantic_settings import BaseSettings

_settings_env_file = os.environ.get("SETTINGS_ENV_FILE", ".env")


class Settings(BaseSettings):
    SETTINGS_ENV_FILE: str = ".env"
    APP_NAME: str = "MyApp"
    APP_ENV: str = "development"
    APP_DEBUG: bool = True
    LLM_FAKE_MODE: bool = False
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"
    TRUST_PROXY_HEADERS: bool = False
    AUDIT_RETENTION_DAYS: int = 180

    DB_HOST: str = "127.0.0.1"
    DB_PORT: int = 3306
    DB_USER: str = "root"
    DB_PASSWORD: str = ""
    DB_NAME: str = "myapp"

    # Redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = ""
    REDIS_DB: int = 0

    # MinIO
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_BUCKET: str = "knowledge-docs"
    MINIO_SECURE: bool = False

    # Milvus 与知识库处理
    MILVUS_URI: str = "http://localhost:19531"
    MILVUS_TOKEN: str = ""
    MILVUS_COLLECTION_PREFIX: str = "cg_kb_"
    KB_MAX_FILE_MB: int = 20
    KB_INDEX_CONCURRENCY: int = 2
    TOOL_HTTP_ALLOW_PRIVATE: bool = False
    TOOL_DB_ALLOW_PRIVATE: bool = False

    # 本地压测/手写基线脚本的配置；普通业务流程不使用这些值。
    CG_MOCK_FIRST_TOKEN_MS: float = 800
    CG_MOCK_TOKENS_PER_SECOND: float = 30
    CG_MOCK_OUTPUT_TOKENS: int = 200
    CG_MOCK_ERROR_RATE: float = 0
    CG_BASELINE_DB: str = ".cache/loadtest/manual.sqlite"

    # 敏感字段加密（Fernet 密钥），任务 02 使用
    ENCRYPTION_KEY: str = ""

    # JWT
    JWT_SECRET_KEY: str = ""
    JWT_EXPIRE_MINUTES: int = 30

    # 对话模型：DeepSeek
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com"
    DEEPSEEK_MODEL: str = "deepseek-flash"

    # 向量化模型
    EMBEDDING_PROVIDER: str = "dashscope"
    EMBEDDING_API_KEY: str = ""
    EMBEDDING_BASE_URL: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    EMBEDDING_MODEL: str = "qwen3.7-text-embedding-flash"
    EMBEDDING_DIM: int = 1024
    EMBEDDING_BATCH_SIZE: int = 10
    EMBEDDING_PRICE_PER_1K: float = 0.000125
    MONTHLY_BUDGET_CNY: float = 100.0

    # 初始管理员（seed_admin.py 使用）
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = ""
    ADMIN_EMAIL: str = "admin@example.com"

    LOG_LEVEL: str = "DEBUG"
    LOG_DIR: str = "logs"

    @property
    def DATABASE_URL(self) -> str:
        return (
            f"mysql+asyncmy://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
            f"?charset=utf8mb4"
        )

    # 指定环境变量文件
    model_config = {
        "env_file": None if _settings_env_file in {"", "none"} else _settings_env_file,
        "env_file_encoding": "utf-8",
    }


# 保存到内存缓存中。以后直接获取。
@lru_cache  # lru 把对象实例保存到内存中。这是一种单例的实现
def get_settings() -> Settings:
    return Settings()
