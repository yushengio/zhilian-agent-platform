import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import ResponseSchema
from src.core.csv_utils import csv_safe
from src.core.deps import require_permission
from src.infra.database import get_db
from src.modules.audit.service import list_audit_logs

router = APIRouter(
    prefix="/audit-logs",
    tags=["审计日志"],
    dependencies=[Depends(require_permission("audit:read"))],
)


@router.get("")
async def get_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = None,
    user_id: int | None = None,
    module: str | None = None,
    action: str | None = None,
    status: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    db: AsyncSession = Depends(get_db),
):
    return ResponseSchema(
        data=await list_audit_logs(
            db,
            page=page,
            page_size=page_size,
            keyword=keyword,
            user_id=user_id,
            module=module,
            action=action,
            status=status,
            start_date=start_date,
            end_date=end_date,
        )
    )


@router.get("/export")
async def export_logs(
    keyword: str | None = None,
    user_id: int | None = None,
    module: str | None = None,
    action: str | None = None,
    status: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    db: AsyncSession = Depends(get_db),
):
    data = await list_audit_logs(
        db,
        page=1,
        page_size=10000,
        keyword=keyword,
        user_id=user_id,
        module=module,
        action=action,
        status=status,
        start_date=start_date,
        end_date=end_date,
    )

    def stream():
        out = io.StringIO()
        out.write("\ufeff")
        writer = csv.writer(out)
        writer.writerow(
            [
                "created_at",
                "username",
                "action",
                "module",
                "resource_name",
                "ip_address",
                "status",
            ]
        )
        for row in data["items"]:
            writer.writerow(
                [
                    csv_safe(row[k])
                    for k in (
                        "created_at",
                        "username",
                        "action",
                        "module",
                        "resource_name",
                        "ip_address",
                        "status",
                    )
                ]
            )
            yield out.getvalue()
            out.seek(0)
            out.truncate(0)

    return StreamingResponse(
        stream(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=audit-logs.csv"},
    )
