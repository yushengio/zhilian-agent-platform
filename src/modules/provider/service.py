import time

import httpx
from cryptography.fernet import InvalidToken
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult
from src.core.deps import PageParams
from src.core.exceptions import BizException
from src.core.url_utils import validate_http_url
from src.modules.provider.model import ModelProvider
from src.modules.provider.repository import ProviderRepository
from src.modules.provider.schema import (
    SUPPORTED_PROVIDER_TYPES,
    ProviderCreate,
    ProviderRead,
    ProviderUpdate,
)
from src.utils.crypto_utils import decrypt, encrypt


class ProviderService:
    def __init__(self, db: AsyncSession):
        self.repo = ProviderRepository(db)

    def _to_read(self, provider: ModelProvider, model_count: int = 0) -> ProviderRead:
        return ProviderRead(
            id=provider.id,
            name=provider.name,
            type=provider.type,
            status=provider.status,
            endpoint=provider.endpoint,
            description=provider.description,
            model_count=model_count,
            has_api_key=bool(provider.api_key),
        )

    async def validate_endpoint(self, endpoint: str, provider_type: str) -> None:
        try:
            await validate_http_url(endpoint, allow_private=provider_type == "local")
        except ValueError as exc:
            raise BizException(code=40004, message=str(exc)) from None

    async def create_provider(self, data: ProviderCreate) -> ProviderRead:
        await self.validate_endpoint(data.endpoint, data.type)
        # 1. 检查名称是否已存在
        existing = await self.repo.get_by_name(data.name)
        if existing:
            raise BizException(code=40001, message=f"供应商 '{data.name}' 已存在")

        # 2. 创建 ORM 对象
        provider = ModelProvider(
            name=data.name,
            type=data.type,
            endpoint=data.endpoint,
            api_key=encrypt(data.api_key) if data.api_key else None,
            description=data.description,
            status="disconnected",  # 新建默认未连接
        )

        # 3. 保存到数据库
        provider = await self.repo.create(provider)
        return self._to_read(provider)

    async def _get_provider_entity(self, provider_id: int) -> ModelProvider:
        provider = await self.repo.get_by_id(provider_id)
        if not provider:
            raise BizException(code=40002, message="供应商不存在")
        return provider

    async def get_provider(self, provider_id: int) -> ProviderRead:
        provider = await self._get_provider_entity(provider_id)
        return self._to_read(provider, await self.repo.get_model_count(provider_id))

    async def list_providers(self, params: PageParams) -> PageResult[ProviderRead]:
        """分页查询供应商列表"""
        items, total = await self.repo.search_page_with_model_count(
            offset=params.offset,
            limit=params.page_size,
            keyword=params.keyword,
        )
        return PageResult(
            items=[
                self._to_read(provider, model_count) for provider, model_count in items
            ],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )

    async def update_provider(
        self, provider_id: int, data: ProviderUpdate
    ) -> ProviderRead:
        provider = await self._get_provider_entity(provider_id)

        endpoint = data.endpoint if data.endpoint is not None else provider.endpoint
        provider_type = data.type if data.type is not None else provider.type
        connection_changed = (
            endpoint != provider.endpoint
            or provider_type != provider.type
            or data.api_key is not None
        )
        if connection_changed:
            if provider_type not in SUPPORTED_PROVIDER_TYPES:
                raise BizException(code=40006, message="暂不支持该供应商类型，请先调整为支持的 OpenAI 兼容类型")
            await self.validate_endpoint(endpoint, provider_type)
        # 换地址不能把只写密钥交给新主机；只有本次显式提供的新 Key 可继续使用。
        if endpoint != provider.endpoint and data.api_key is None:
            provider.api_key = None
            provider.status = "disconnected"
        # 只更新非 None 的字段
        if data.name is not None:
            provider.name = data.name
        if data.type is not None:
            provider.type = data.type
        if data.endpoint is not None:
            provider.endpoint = data.endpoint
        if data.api_key is not None:
            provider.api_key = encrypt(data.api_key) if data.api_key else None
        if data.description is not None:
            provider.description = data.description

        provider = await self.repo.update(provider)
        return self._to_read(provider, await self.repo.get_model_count(provider_id))

    async def get_api_key(self, provider_id: int) -> str | None:
        provider = await self.repo.get_by_id(provider_id)
        if provider is None or provider.api_key is None:
            return None
        try:
            return decrypt(provider.api_key)
        except InvalidToken:
            raise BizException(code=40005, message="供应商 API Key 无法解密，请在供应商页面重新填写") from None

    async def delete_provider(self, provider_id: int) -> None:
        from src.modules.agent.references import reject_referenced_resource

        await reject_referenced_resource(self.repo.db, "provider", provider_id)
        # 先确认存在
        await self.get_provider(provider_id)
        await self.repo.delete_by_id(provider_id)

    async def test_connection(self, provider_id: int) -> dict:
        """请求 OpenAI 兼容的 models 接口验证供应商连通性。"""
        provider = await self._get_provider_entity(provider_id)
        started = time.perf_counter()
        headers = {}
        try:
            if provider.type not in SUPPORTED_PROVIDER_TYPES:
                raise BizException(code=40006, message="暂不支持该供应商类型，请先调整为支持的 OpenAI 兼容类型")
            await self.validate_endpoint(provider.endpoint, provider.type)
            api_key = await self.get_api_key(provider_id)
        except BizException as exc:
            return {"success": False, "message": exc.message, "latency_ms": 0}
        if not api_key and provider.type != "local":
            return {"success": False, "message": "未配置 API Key，请在供应商页面重新填写", "latency_ms": 0}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        try:
            async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
                response = await client.get(
                    f"{provider.endpoint.rstrip('/')}/models", headers=headers
                )
            latency_ms = int((time.perf_counter() - started) * 1000)
            if response.status_code >= 300:
                if response.status_code in (401, 403):
                    message = "供应商认证失败，请检查 API Key"
                elif response.status_code == 429:
                    message = "供应商限流或额度不足"
                else:
                    message = f"供应商返回 HTTP {response.status_code}"
                provider.status = "error"
                await self.repo.update(provider)
                return {"success": False, "message": message, "latency_ms": latency_ms}
            payload = response.json()
            models = [
                item["id"]
                for item in payload.get("data", [])
                if isinstance(item, dict) and isinstance(item.get("id"), str)
            ][:20]
            provider.status = "connected"
            await self.repo.update(provider)
            return {
                "success": True,
                "message": "连接成功",
                "latency_ms": latency_ms,
                "models": models,
            }
        except httpx.TimeoutException:
            provider.status = "error"
            await self.repo.update(provider)
            return {
                "success": False,
                "message": "连接供应商超时",
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        except httpx.HTTPError:
            provider.status = "error"
            await self.repo.update(provider)
            return {
                "success": False,
                "message": "无法连接供应商地址",
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        except (ValueError, TypeError):
            provider.status = "error"
            await self.repo.update(provider)
            return {
                "success": False,
                "message": "供应商响应格式无效",
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
