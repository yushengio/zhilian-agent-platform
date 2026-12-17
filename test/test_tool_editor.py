import pytest
from sqlalchemy import select

from src.infra.database import AsyncSessionLocal
from src.modules.tool.model import Tool
from src.utils.crypto_utils import decrypt
from test.test_security import add_user, token_for


@pytest.mark.asyncio(loop_scope="session")
async def test_tool_http_edit_preserves_schema_state_config_and_masked_key(client):
    user = await add_user("tool-editor", superuser=True)
    headers = {"Authorization": "Bearer " + token_for(user)}
    parameters = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "input": {
                "type": "object",
                "properties": {
                    "tags": {
                        "type": "array",
                        "items": {"enum": ["a", "b"]},
                        "default": [],
                    },
                },
                "additionalProperties": {"type": "string"},
            },
        },
        "required": ["input"],
    }
    body = {
        "name": "editor-original",
        "description": "管理描述",
        "type": "http_api",
        "function_definition": {
            "name": "editor-func",
            "description": "函数独立描述",
            "parameters": parameters,
        },
        "config": {
            "method": "POST",
            "url": "https://example.test",
            "headers": {"Authorization": "synthetic-only"},
            "body_template": {"input": "{input}"},
            "timeout": 17000,
            "max_response_chars": 888,
        },
    }
    created = (await client.post("/api/v1/tools", headers=headers, json=body)).json()
    assert created["code"] == 200, created
    tool_id = created["data"]["id"]
    await client.post(f"/api/v1/tools/{tool_id}/enable", headers=headers)
    loaded = (await client.get(f"/api/v1/tools/{tool_id}", headers=headers)).json()[
        "data"
    ]
    assert loaded["config"]["headers"] == {"Authorization": "******"}
    updated = (
        await client.put(
            f"/api/v1/tools/{tool_id}",
            headers=headers,
            json={
                "name": "editor-updated",
                "description": "更新管理信息",
                "config": loaded["config"],
                "function_definition": loaded["function_definition"],
            },
        )
    ).json()
    assert updated["code"] == 200, updated
    assert updated["data"]["id"] == tool_id
    assert updated["data"]["status"] == "enabled"
    assert updated["data"]["function_definition"] == body["function_definition"]
    assert updated["data"]["config"] == loaded["config"]
    async with AsyncSessionLocal() as db:
        rows = (await db.scalars(select(Tool))).all()
        assert len(rows) == 1
        assert decrypt(rows[0].config["headers"]["Authorization"]) == "synthetic-only"
    # 单独管理字段的部分更新同样保留配置。
    renamed = (
        await client.put(
            f"/api/v1/tools/{tool_id}", headers=headers, json={"name": "rename-only"}
        )
    ).json()["data"]
    assert renamed["status"] == "enabled"
    assert renamed["function_definition"] == body["function_definition"]
    assert renamed["config"] == loaded["config"]


@pytest.mark.asyncio(loop_scope="session")
async def test_tool_edit_rejects_missing_and_unprivileged_requests(client):
    user = await add_user("tool-no-write")
    headers = {"Authorization": "Bearer " + token_for(user)}
    response = await client.put(
        "/api/v1/tools/999", headers=headers, json={"name": "x"}
    )
    assert response.status_code == 403
    admin = await add_user("tool-admin", superuser=True)
    result = (
        await client.get(
            "/api/v1/tools/999", headers={"Authorization": "Bearer " + token_for(admin)}
        )
    ).json()
    assert result["code"] == 44002
