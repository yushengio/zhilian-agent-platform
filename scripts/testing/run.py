"""隔离验收入口：不加载任何 dotenv 文件，子进程继承相同配置。"""

import os
import sys

import pytest

os.environ.update(
    SETTINGS_ENV_FILE="none",
    DB_NAME="chenguang_test",
    REDIS_DB="15",
    DB_PASSWORD="123456",
    REDIS_PASSWORD="123456",
    MINIO_SECRET_KEY="minioadmin123",
    JWT_SECRET_KEY="test-jwt-secret-key-0123456789abcdef0123456789abcdef0123456789abcd",
    ENCRYPTION_KEY="MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
    ADMIN_PASSWORD="test-admin-password",
    APP_DEBUG="false",
)
raise SystemExit(pytest.main(sys.argv[1:] or ["-q"]))
