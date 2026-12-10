"""压测专用进程环境。绝不加载dotenv，任何数据库访问前检查隔离。"""

import os


def configure():
    if (
        os.environ.get("DB_NAME", "chenguang_test") != "chenguang_test"
        or os.environ.get("REDIS_DB", "15") != "15"
    ):
        raise RuntimeError("压测只允许 chenguang_test / Redis15")
    defaults = {
        "DB_HOST": "127.0.0.1",
        "DB_PORT": "3306",
        "DB_USER": "root",
        "DB_PASSWORD": "123456",
        "REDIS_HOST": "127.0.0.1",
        "REDIS_PORT": "6379",
        "REDIS_PASSWORD": "123456",
        "MINIO_SECRET_KEY": "minioadmin123",
        "JWT_SECRET_KEY": "loadtest-only-jwt-secret-0123456789abcdef0123456789abcdef",
        "ENCRYPTION_KEY": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
        "ADMIN_PASSWORD": "loadtest-only-admin-password",
    }
    for key, value in defaults.items():
        os.environ.setdefault(key, value)
    os.environ.update(
        SETTINGS_ENV_FILE="none",
        DB_NAME="chenguang_test",
        REDIS_DB="15",
        APP_ENV="test",
        APP_DEBUG="false",
        LLM_FAKE_MODE="false",
        EMBEDDING_BASE_URL="http://127.0.0.1:8091/v1",
        EMBEDDING_API_KEY="synthetic-local-embedding",
        LOG_DIR=".cache/loadtest/logs",
        LOG_LEVEL="INFO",
    )


def assert_isolated():
    from src.core.config import Settings, get_settings

    value = get_settings()
    if (
        value.DB_NAME != "chenguang_test"
        or value.REDIS_DB != 15
        or Settings.model_config["env_file"] is not None
    ):
        raise RuntimeError("压测配置隔离或dotenv禁用失败")
    return value
