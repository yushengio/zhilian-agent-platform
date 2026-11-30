import json
from unittest.mock import AsyncMock

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import Request
from sqlalchemy import select

from src.core.config import get_settings
from src.core.exceptions import BizException
from src.infra.database import AsyncSessionLocal
from src.modules.provider.model import ModelProvider
from src.modules.provider.schema import ProviderCreate, ProviderUpdate
from src.modules.provider.service import ProviderService
from test.test_security import add_user, token_for


@pytest.mark.asyncio(loop_scope="session")
async def test_e1_changing_endpoint_clears_existing_key():
    async with AsyncSessionLocal() as db:
        svc = ProviderService(db)
        provider = await svc.create_provider(
            ProviderCreate(
                name="key",
                type="custom",
                endpoint="https://8.8.8.8/v1",
                api_key="old-key",
            )
        )
        changed = await svc.update_provider(
            provider.id, ProviderUpdate(endpoint="https://1.1.1.1/v1")
        )
        assert changed.has_api_key is False
        assert await svc.get_api_key(provider.id) is None
        changed = await svc.update_provider(
            provider.id,
            ProviderUpdate(endpoint="https://8.8.8.8/v1", api_key="new-key"),
        )
        assert changed.has_api_key
        assert await svc.get_api_key(provider.id) == "new-key"


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://127.0.0.1:1234",
        "http://169.254.169.254",
        "http://100.64.0.1",
        "file:///tmp/x",
    ],
)
@pytest.mark.asyncio(loop_scope="session")
async def test_e1_private_provider_addresses_rejected(endpoint):
    async with AsyncSessionLocal() as db:
        with pytest.raises(BizException):
            await ProviderService(db).create_provider(
                ProviderCreate(name="private", type="custom", endpoint=endpoint)
            )


@pytest.mark.asyncio(loop_scope="session")
async def test_e1_local_allowed_but_redirect_is_failure(monkeypatch):
    original = httpx.AsyncClient
    monkeypatch.setattr(
        "src.modules.provider.service.httpx.AsyncClient",
        lambda **kw: original(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    302, headers={"location": "http://127.0.0.1"}, json={"data": []}
                )
            ),
            **kw,
        ),
    )
    async with AsyncSessionLocal() as db:
        svc = ProviderService(db)
        provider = await svc.create_provider(
            ProviderCreate(
                name="local", type="local", endpoint="http://localhost:11434/v1"
            )
        )
        assert not (await svc.test_connection(provider.id))["success"]


@pytest.mark.asyncio(loop_scope="session")
async def test_e2_wrong_key_is_business_error_and_migration_keeps_ciphertext():
    from scripts.encrypt_provider_keys import encrypt_provider_keys

    broken = Fernet(Fernet.generate_key()).encrypt(b"real-key").decode()
    async with AsyncSessionLocal() as db:
        provider = ModelProvider(
            name="broken", type="custom", endpoint="https://8.8.8.8", api_key=broken
        )
        db.add(provider)
        await db.commit()
        pid = provider.id
        with pytest.raises(BizException) as error:
            await ProviderService(db).get_api_key(pid)
        assert "重新填写" in error.value.message
        assert not (await ProviderService(db).test_connection(pid))["success"]
    assert await encrypt_provider_keys() == 0
    async with AsyncSessionLocal() as db:
        assert (await db.get(ModelProvider, pid)).api_key == broken


@pytest.mark.asyncio(loop_scope="session")
async def test_e3_long_login_headers_do_not_break_business_error(client):
    response = await client.post(
        "/api/v1/auth/login",
        headers={"user-agent": "x" * 1000},
        json={
            "username": "u" * 300,
            "password": "wrong",
            "captcha_key": "missing",
            "captcha_code": "x",
        },
    )
    assert response.status_code == 200
    assert response.json()["code"] != 200


@pytest.mark.asyncio(loop_scope="session")
async def test_e3_audit_failure_does_not_break_business_write(client, monkeypatch):
    user = await add_user("audit-failure", superuser=True)

    class BrokenAudit:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        def add(self, *args):
            pass

        async def commit(self):
            raise RuntimeError("storage error")

    monkeypatch.setattr("src.modules.audit.service.AsyncSessionLocal", BrokenAudit)
    response = await client.post(
        "/api/v1/providers",
        headers={"Authorization": f"Bearer {token_for(user)}"},
        json={"name": "saved", "type": "custom", "endpoint": "https://8.8.8.8"},
    )
    assert response.status_code == 200 and response.json()["code"] == 200
    async with AsyncSessionLocal() as db:
        assert (
            await db.scalar(select(ModelProvider).where(ModelProvider.name == "saved"))
            is not None
        )


def test_e3_invalid_forwarded_ip_falls_back(monkeypatch):
    from src.core.request_utils import get_client_ip

    monkeypatch.setattr(get_settings(), "TRUST_PROXY_HEADERS", True)
    request = Request(
        {
            "type": "http",
            "client": ("8.8.8.8", 123),
            "headers": [(b"x-forwarded-for", b"invalid-value")],
        }
    )
    assert get_client_ip(request) == "8.8.8.8"


@pytest.mark.asyncio(loop_scope="session")
async def test_e3_audit_fields_and_detail_are_bounded():
    from src.modules.audit.model import AuditLog
    from src.modules.audit.service import audit

    request = Request(
        {
            "type": "http",
            "client": ("8.8.8.8", 123),
            "headers": [(b"user-agent", b"x" * 1000)],
        }
    )
    await audit(
        request,
        None,
        "x" * 100,
        "m" * 100,
        resource_id="r" * 200,
        resource_name="n" * 400,
        detail={"long": "中" * 6000},
    )
    async with AsyncSessionLocal() as db:
        row = await db.scalar(select(AuditLog))
        assert (
            row
            and len(row.user_agent) == 500
            and len(row.action) == 30
            and len(row.resource_name) == 200
        )
        assert len(json.dumps(row.detail, ensure_ascii=False).encode()) <= 4096
        assert row.detail["truncated"] is True


@pytest.mark.asyncio(loop_scope="session")
async def test_e4_bounded_upload_and_safe_filename():
    from src.core.upload_utils import read_upload, safe_filename

    class CountingFile:
        def __init__(self):
            self.read_bytes = 0

        async def read(self, size):
            assert size > 0
            self.read_bytes += size
            return b"x" * size

    file = CountingFile()
    with pytest.raises(BizException):
        await read_upload(file, 1024 * 1024)
    assert file.read_bytes <= 1024 * 1024 + 65536
    assert safe_filename(r"C:\upload\notes.txt") == "notes.txt"
    assert safe_filename("../../notes.txt") == "notes.txt"
    for value in ["", "/", "x" * 256, ".."]:
        with pytest.raises(BizException):
            safe_filename(value)


@pytest.mark.asyncio(loop_scope="session")
async def test_e4_content_length_rejected_before_read():
    from src.core.upload_utils import read_upload

    file = AsyncMock()
    with pytest.raises(BizException):
        await read_upload(file, 1024, content_length="999999")
    file.read.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_e5_stream_quota_rate_and_concurrency_and_cancel():
    from src.infra.chat_limits import acquire_chat_slot
    from src.infra.redis_cache import _redis_client as redis

    async with AsyncSessionLocal() as db:
        from src.modules.system_settings.model import SystemSetting

        db.add(SystemSetting(key="chat_rate_limit_per_minute", value=4))
        await db.commit()
        leases = [await acquire_chat_slot(88, db, redis) for _ in range(3)]
        with pytest.raises(Exception) as error:
            await acquire_chat_slot(88, db, redis)
        assert error.value.status_code == 429 and error.value.headers["Retry-After"]
        await leases[0].release()
        # 第四次请求被并发拒绝但仍计入速率，换用户检验流关闭释放。
        lease = await acquire_chat_slot(89, db, redis)

        async def source():
            yield "first"
            yield "second"

        wrapped = lease.wrap(source())
        assert await anext(wrapped) == "first"
        await wrapped.aclose()
        assert await redis.zcard("chat:active:89") == 0
        for item in leases:
            await item.release()
        with pytest.raises(Exception) as error:
            await acquire_chat_slot(88, db, redis)
        assert error.value.status_code == 429


@pytest.mark.asyncio(loop_scope="session")
async def test_e5_limit_is_http429_on_both_endpoints(client, monkeypatch):
    from src.infra.redis_cache import _redis_client as redis
    from src.modules.system_settings.model import SystemSetting

    user = await add_user("chat-rate", superuser=True)
    async with AsyncSessionLocal() as db:
        db.add(SystemSetting(key="chat_rate_limit_per_minute", value=1))
        await db.commit()
    await redis.set(f"chat:rate:{user.id}", 1, ex=60)
    headers = {"Authorization": f"Bearer {token_for(user)}"}
    for path, body in [
        ("/api/v1/chat/stream", {"model_id": 1, "message": "hi"}),
        ("/api/v1/agents/1/chat", {"message": "hi"}),
    ]:
        response = await client.post(path, headers=headers, json=body)
        assert response.status_code == 429
        assert int(response.headers["retry-after"]) > 0


@pytest.mark.asyncio(loop_scope="session")
async def test_e1_cleared_key_never_sent_and_bad_legacy_endpoint_is_blocked(
    monkeypatch,
):
    from src.infra.llm_client import resolve_target
    from src.modules.model.model import LLMModel

    async with AsyncSessionLocal() as db:
        svc = ProviderService(db)
        provider = await svc.create_provider(
            ProviderCreate(
                name="change",
                type="custom",
                endpoint="https://8.8.8.8",
                api_key="saved",
            )
        )
        await svc.update_provider(
            provider.id, ProviderUpdate(endpoint="https://1.1.1.1")
        )
        network = AsyncMock()
        monkeypatch.setattr("src.modules.provider.service.httpx.AsyncClient", network)
        result = await svc.test_connection(provider.id)
        assert not result["success"] and "未配置" in result["message"]
        network.assert_not_called()
        entity = await db.get(ModelProvider, provider.id)
        entity.endpoint = "http://169.254.169.254"
        model = LLMModel(name="bad", model_id="bad", provider_id=provider.id)
        db.add(model)
        await db.flush()
        with pytest.raises(BizException):
            await resolve_target(db, model.id)


@pytest.mark.asyncio(loop_scope="session")
async def test_e5_expired_slot_and_stream_exception_release():
    from src.infra.chat_limits import acquire_chat_slot
    from src.infra.redis_cache import _redis_client as redis

    await redis.zadd("chat:active:90", {"dead": 0})
    async with AsyncSessionLocal() as db:
        lease = await acquire_chat_slot(90, db, redis)
    assert await redis.zcard("chat:active:90") == 1

    async def stream():
        yield "first"
        raise RuntimeError("mock stream error")

    wrapper = lease.wrap(stream())
    assert await anext(wrapper) == "first"
    with pytest.raises(RuntimeError):
        await anext(wrapper)
    assert await redis.zcard("chat:active:90") == 0


@pytest.mark.asyncio(loop_scope="session")
async def test_e1_model_client_never_follows_redirect(monkeypatch):
    import httpx2

    from src.infra import llm_client
    from test.test_llm_clients import make_target

    captured = []

    def handler(request):
        captured.append(str(request.url))
        return httpx2.Response(
            307,
            headers={"location": "http://169.254.169.254/latest/meta-data"},
            json={"error": {"message": "redirect"}},
        )

    original = llm_client.AsyncOpenAI

    def factory(**kwargs):
        existing = kwargs.pop("http_client", None)
        return original(
            **kwargs,
            http_client=httpx2.AsyncClient(
                transport=httpx2.MockTransport(handler),
                follow_redirects=existing.follow_redirects if existing else True,
            ),
        )

    monkeypatch.setattr(llm_client, "AsyncOpenAI", factory)
    with pytest.raises(BizException):
        await llm_client.chat(make_target(), [{"role": "user", "content": "x"}])
    assert len(captured) == 1 and "169.254" not in captured[0]


@pytest.mark.asyncio(loop_scope="session")
async def test_e5_anyio_disconnect_releases_before_scope_exit():
    import anyio

    from src.infra.chat_limits import acquire_chat_slot
    from src.infra.redis_cache import _redis_client as redis

    async with AsyncSessionLocal() as db:
        lease = await acquire_chat_slot(91, db, redis)

    async def stream():
        yield "first"
        await anyio.sleep(10)

    with anyio.CancelScope() as scope:
        wrapper = lease.wrap(stream())
        await anext(wrapper)
        scope.cancel()
        await wrapper.aclose()
    assert await redis.zcard("chat:active:91") == 0
