"""SQL AST、数据源安全、密码和查询集成契约。"""

import pytest


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM example",
        "INSERT INTO example VALUES(1)",
        "SELECT 1; SELECT 2",
        "SELECT * FROM example FOR UPDATE",
        "SELECT * FROM example LOCK IN SHARE MODE",
        "SELECT * INTO OUTFILE '/tmp/x' FROM example",
        "SELECT LOAD_FILE('/etc/passwd')",
        "SELECT SLEEP(1)",
        "SELECT BENCHMARK(10,1)",
        'SELECT GET_LOCK("x",1)',
        "SELECT @x:=1",
        "SELECT * FROM zhilian.users",
        "SELECT /*!50000 SLEEP(1) */ 1",
        "WITH x AS (SELECT 1) DELETE FROM example",
        "SELECT custom_function(1)",
        "SELECT * FROM example WHERE id=:undeclared",
    ],
)
def test_sql_rejects_side_effects_and_undeclared_bindings(sql):
    from src.modules.tool.db_query import validate_db_config

    with pytest.raises(ValueError):
        validate_db_config({"datasource_id": 1, "sql": sql}, {"properties": {}})


def test_sql_accepts_select_cte_and_binds_without_string_substitution():
    from src.modules.tool.db_query import validate_db_config

    cfg = validate_db_config(
        {
            "datasource_id": 1,
            "sql": "WITH q AS (SELECT id FROM example WHERE name=:name) SELECT COUNT(*) FROM q",
        },
        {"properties": {"name": {"type": "string"}}},
    )
    assert cfg["max_rows"] == 100 and cfg["timeout"] == 10000
    with pytest.raises(ValueError):
        validate_db_config({**cfg, "max_rows": 1001}, {"properties": {"name": {}}})


@pytest.mark.asyncio(loop_scope="session")
async def test_datasource_private_and_self_database_protection(monkeypatch):
    from src.core.config import get_settings
    from src.modules.tool.datasources.security import validate_address

    settings = get_settings()
    assert not settings.TOOL_DB_ALLOW_PRIVATE
    with pytest.raises(ValueError):
        await validate_address("127.0.0.1", 3306, "other")
    monkeypatch.setattr(settings, "TOOL_DB_ALLOW_PRIVATE", True)
    with pytest.raises(ValueError):
        await validate_address(settings.DB_HOST, settings.DB_PORT, settings.DB_NAME)
    # 新旧开发库都不能通过公网地址别名绕过开发数据隔离。
    for database in ("zhilian", "chenguang"):
        with pytest.raises(ValueError, match="禁止查询平台开发数据库"):
            await validate_address("db.example.com", 3306, database)
    await validate_address("127.0.0.1", 3306, "external_test")


@pytest.mark.asyncio(loop_scope="session")
async def test_datasource_api_permissions_password_and_references(client, monkeypatch):
    from src.core.config import get_settings
    from src.infra.database import AsyncSessionLocal
    from src.modules.tool.datasources.model import ToolDatasource
    from src.utils.crypto_utils import decrypt
    from test.test_review_20261130 import resources
    from test.test_security import add_user, token_for

    user, *_ = await resources()
    headers = {"Authorization": "Bearer " + token_for(user)}
    settings = get_settings()
    monkeypatch.setattr(settings, "TOOL_DB_ALLOW_PRIVATE", True)
    body = {
        "name": "example",
        "host": "127.0.0.1",
        "port": settings.DB_PORT,
        "database": "external_test",
        "username": "reader",
        "password": "synthetic-secret",
    }
    created = (
        await client.post("/api/v1/tool-datasources", headers=headers, json=body)
    ).json()
    assert created["code"] == 200
    data = created["data"]
    did = data["id"]
    assert data["password"] == "******" and "synthetic-secret" not in str(created)
    async with AsyncSessionLocal() as db:
        stored = await db.get(ToolDatasource, did)
        assert (
            stored.password != body["password"]
            and decrypt(stored.password) == body["password"]
        )
    update = await client.put(
        f"/api/v1/tool-datasources/{did}",
        headers=headers,
        json={**body, "password": "******"},
    )
    assert update.json()["code"] == 200
    cross = await client.put(
        f"/api/v1/tool-datasources/{did}",
        headers=headers,
        json={**body, "host": "192.168.1.2", "password": "******"},
    )
    assert cross.json()["code"] != 200
    definition = {
        "name": "query_example",
        "description": "查询示例",
        "parameters": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
            "additionalProperties": False,
        },
    }
    tool = (
        await client.post(
            "/api/v1/tools",
            headers=headers,
            json={
                "name": "example query",
                "type": "db_query",
                "function_definition": definition,
                "config": {
                    "datasource_id": did,
                    "sql": "SELECT id FROM example WHERE name=:name",
                },
            },
        )
    ).json()
    assert tool["code"] == 200
    assert (
        await client.delete(f"/api/v1/tool-datasources/{did}", headers=headers)
    ).json()["code"] == 409
    restricted = await add_user("no-datasource-permission")
    denied = await client.get(
        "/api/v1/tool-datasources",
        headers={"Authorization": "Bearer " + token_for(restricted)},
    )
    assert denied.status_code == 403
    for method, path in [
        ("post", "/api/v1/tool-datasources"),
        ("put", f"/api/v1/tool-datasources/{did}"),
        ("delete", f"/api/v1/tool-datasources/{did}"),
        ("post", f"/api/v1/tool-datasources/{did}/test"),
    ]:
        result = await getattr(client, method)(
            path,
            headers={"Authorization": "Bearer " + token_for(restricted)},
            **({"json": body} if method in {"post", "put"} else {}),
        )
        assert result.status_code == 403


@pytest.mark.asyncio(loop_scope="session")
async def test_password_max_length_is_masked_before_read_validation(
    client, monkeypatch
):
    from src.core.config import get_settings
    from test.test_security import add_user, token_for

    user = await add_user("long-password-admin", superuser=True)
    monkeypatch.setattr(get_settings(), "TOOL_DB_ALLOW_PRIVATE", True)
    result = await client.post(
        "/api/v1/tool-datasources",
        headers={"Authorization": "Bearer " + token_for(user)},
        json={
            "name": "long",
            "host": "127.0.0.1",
            "database": "external_test",
            "username": "reader",
            "password": "x" * 2000,
        },
    )
    assert (
        result.json()["code"] == 200 and result.json()["data"]["password"] == "******"
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_mysql_binding_rows_serialization_readonly_and_client_timeout(
    monkeypatch,
):
    from types import SimpleNamespace

    from sqlalchemy import text

    from src.core.config import get_settings
    from src.infra.database import engine
    from src.modules.tool.db_query import run_query, validate_db_config
    from src.utils.crypto_utils import encrypt

    settings = get_settings()
    source = SimpleNamespace(
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        database="zhilian_test",
        username=settings.DB_USER,
        password=encrypt(settings.DB_PASSWORD),
    )
    platform = SimpleNamespace(
        DB_HOST=settings.DB_HOST,
        DB_PORT=settings.DB_PORT,
        DB_NAME="zhilian",
        TOOL_DB_ALLOW_PRIVATE=True,
    )
    monkeypatch.setattr(
        "src.modules.tool.datasources.security.get_settings", lambda: platform
    )
    async with engine.begin() as db:
        await db.execute(
            text(
                "CREATE TABLE IF NOT EXISTS cg_tool_example (id INT PRIMARY KEY, name VARCHAR(200), amount DECIMAL(10,2), happened DATETIME, payload BLOB)"
            )
        )
        await db.execute(text("DELETE FROM cg_tool_example"))
        await db.execute(
            text(
                "INSERT INTO cg_tool_example VALUES (1,'safe',12.30,'2026-12-10 00:00:00',X'6162'),(2,'other',1.00,'2026-12-11 00:00:00',X'63')"
            )
        )
    try:
        cfg = validate_db_config(
            {
                "datasource_id": 1,
                "sql": "SELECT * FROM cg_tool_example WHERE name=:name",
            },
            {"properties": {"name": {"type": "string"}}},
        )
        result = await run_query(
            source, cfg["sql"], {"name": "x' OR 1=1 --"}, 100, 1000
        )
        assert result["rows"] == []
        result = await run_query(source, cfg["sql"], {"name": "safe"}, 100, 1000)
        assert (
            result["rows"][0]["amount"] == "12.30"
            and result["rows"][0]["happened"] == "2026-12-10T00:00:00"
            and result["rows"][0]["payload"] == {"base64": "YWI="}
        )
        result = await run_query(
            source, "SELECT id FROM cg_tool_example ORDER BY id", {}, 1, 1000
        )
        assert result["rows"] == [{"id": 1}] and result["truncated"]
        with pytest.raises(Exception):
            await run_query(source, "DELETE FROM cg_tool_example", {}, 1, 1000)
        # 持有表元数据排他锁，让合法只读查询等待，真实验证客户端总超时。
        async with engine.connect() as blocker:
            await blocker.exec_driver_sql("LOCK TABLES cg_tool_example WRITE")
            try:
                with pytest.raises(TimeoutError):
                    await run_query(
                        source, "SELECT id FROM cg_tool_example", {}, 1, 1000
                    )
            finally:
                await blocker.exec_driver_sql("UNLOCK TABLES")
    finally:
        async with engine.begin() as db:
            await db.execute(text("DROP TABLE cg_tool_example"))
