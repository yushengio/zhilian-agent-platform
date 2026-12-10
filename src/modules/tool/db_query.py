"""MySQL 预设只读模板：AST 校验、命名绑定、独立连接和双重超时。"""

import asyncio
import base64
from datetime import date, datetime, time
from decimal import Decimal

import sqlglot
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from sqlglot import exp
from sqlglot.errors import ErrorLevel

from src.utils.crypto_utils import decrypt

_ALLOWED_FUNCTIONS = {
    "COUNT",
    "SUM",
    "AVG",
    "MIN",
    "MAX",
    "ABS",
    "ROUND",
    "FLOOR",
    "CEIL",
    "CEILING",
    "COALESCE",
    "IF",
    "IFNULL",
    "NULLIF",
    "CAST",
    "TRY_CAST",
    "CONCAT",
    "CONCAT_WS",
    "LOWER",
    "UPPER",
    "LENGTH",
    "CHAR_LENGTH",
    "SUBSTRING",
    "TRIM",
    "DATE",
    "YEAR",
    "MONTH",
    "DAY",
    "CURRENT_DATE",
    "CURRENT_TIMESTAMP",
    "TIME_TO_STR",
    "DATE_DIFF",
    "DATEDIFF",
    "ROW_NUMBER",
    "RANK",
    "DENSE_RANK",
}


def validate_db_config(config, parameters):
    config = dict(config or {})
    sql = config.get("sql")
    if not isinstance(sql, str) or not sql.strip() or len(sql) > 20000:
        raise ValueError("SQL 模板为空或过长")
    try:
        trees = sqlglot.parse(sql, read="mysql", error_level=ErrorLevel.RAISE)
    except Exception:
        raise ValueError("SQL 模板无法解析") from None
    if len(trees) != 1 or not isinstance(trees[0], (exp.Select, exp.Union)):
        raise ValueError("只允许单条 SELECT 或 WITH SELECT")
    tree = trees[0]
    # 注释包括版本注释和优化提示，统一拒绝，防止与服务端语义差异。
    if any(n.comments for n in tree.walk()):
        raise ValueError("SQL 模板不允许注释")
    forbidden = (
        exp.DML,
        exp.DDL,
        exp.Command,
        exp.Into,
        exp.Lock,
        exp.Parameter,
        exp.PropertyEQ,
        exp.Hint,
    )
    for node in tree.walk():
        if isinstance(node, forbidden):
            raise ValueError("SQL 包含写入、锁或会话操作")
        if isinstance(node, exp.Table) and (node.db or node.catalog):
            raise ValueError("不允许跨数据库查询")
        if isinstance(node, exp.Func):
            if (
                isinstance(node, exp.Anonymous)
                or node.sql_name() not in _ALLOWED_FUNCTIONS
            ):
                raise ValueError("SQL 函数不在只读白名单")
    names = {str(p.this) for p in tree.find_all(exp.Placeholder)}
    if not names.issubset((parameters or {}).get("properties", {})):
        raise ValueError("SQL 参数必须在参数定义中声明")
    for key, default, low, high in [
        ("datasource_id", 0, 1, 2**63 - 1),
        ("max_rows", 100, 1, 1000),
        ("timeout", 10000, 1000, 30000),
        ("max_response_chars", 4000, 1, 20000),
    ]:
        value = config.get(key, default)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{key} 超出允许范围")
        config[key] = value
    # 重新生成已解析语句，执行内容与验证过的 AST 一致。
    config["sql"] = tree.sql(dialect="mysql")
    return config


def json_value(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, bytes):
        return {"base64": base64.b64encode(value).decode()}
    return value


async def run_query(datasource, sql, arguments, max_rows, timeout):
    from src.modules.tool.datasources.security import validate_address

    await validate_address(datasource.host, datasource.port, datasource.database)
    engine = create_async_engine(
        URL.create(
            "mysql+asyncmy",
            username=datasource.username,
            password=decrypt(datasource.password) if datasource.password else "",
            host=datasource.host,
            port=datasource.port,
            database=datasource.database,
            query={"charset": "utf8mb4"},
        ),
        poolclass=NullPool,
        connect_args={"connect_timeout": min(10, max(1, timeout / 1000))},
    )
    try:
        async with asyncio.timeout(timeout / 1000):
            async with engine.connect() as connection:
                await connection.exec_driver_sql(
                    f"SET SESSION MAX_EXECUTION_TIME={int(timeout)}"
                )
                await connection.exec_driver_sql("START TRANSACTION READ ONLY")
                try:
                    # 在服务端约束行数，缓冲有限结果；避免取消未缓冲游标时驱动残留读取。
                    bounded_sql = f"SELECT * FROM ({sql}) AS cg_readonly_result LIMIT {int(max_rows) + 1}"
                    result = await connection.execute(text(bounded_sql), arguments)
                    keys = list(result.keys())
                    rows = result.fetchall()
                    return {
                        "columns": keys,
                        "rows": [
                            {
                                key: json_value(value)
                                for key, value in zip(keys, row, strict=True)
                            }
                            for row in rows[:max_rows]
                        ],
                        "truncated": len(rows) > max_rows,
                    }
                finally:
                    await connection.rollback()
    finally:
        await engine.dispose()


async def execute_db_query(config, definition, arguments, ctx):
    from src.modules.tool.datasources.model import ToolDatasource

    config = validate_db_config(config, (definition or {}).get("parameters", {}))
    db = ctx.get("db")
    if db is None:
        raise ValueError("数据库查询需要数据源上下文")
    datasource = await db.get(ToolDatasource, config["datasource_id"])
    if datasource is None or datasource.status != "enabled":
        raise ValueError("数据源不存在或已禁用")
    try:
        return await run_query(
            datasource, config["sql"], arguments, config["max_rows"], config["timeout"]
        )
    except TimeoutError:
        raise
    except Exception:
        raise ValueError("数据库查询失败，请检查数据源、模板或只读权限") from None
