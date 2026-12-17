"""8090专用后端入口，在应用导入前禁用dotenv与真实模型配置。"""

from scripts.loadtest.environment import assert_isolated, configure

configure()
assert_isolated()
from src.main import app  # noqa: E402,F401
