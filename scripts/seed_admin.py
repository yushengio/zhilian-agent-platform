import argparse
import asyncio

from src.core.config import get_settings
from src.infra.database import AsyncSessionLocal
from src.modules.permission.constants import PERMISSIONS
from src.modules.permission.model import Permission
from src.modules.permission.repository import PermissionRepository
from src.modules.role.model import Role
from src.modules.role.repository import RoleRepository
from src.modules.tool.builtins.registry import sync_builtins
from src.modules.user.model import User
from src.modules.user.repository import UserRepository
from src.utils.password_utils import hash_password


async def seed_admin(reset_password: bool = False) -> tuple[int, int, bool]:
    settings = get_settings()
    if not settings.ADMIN_PASSWORD or len(settings.ADMIN_PASSWORD) < 8:
        raise ValueError("ADMIN_PASSWORD 不能为空且至少需要 8 个字符")

    permission_count = role_count = 0
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await sync_builtins(session)
            permission_repo = PermissionRepository(session)
            role_repo = RoleRepository(session)
            user_repo = UserRepository(session)
            permissions_by_code = {}
            for code, name in PERMISSIONS:
                permission = await permission_repo.get_by_code(code)
                if permission is None:
                    permission = await permission_repo.create(
                        Permission(code=code, name=name)
                    )
                    permission_count += 1
                permissions_by_code[code] = permission

            admin_role = await role_repo.get_by_code("admin")
            if admin_role is None:
                admin_role = await role_repo.create(Role(code="admin", name="管理员"))
                role_count += 1
            admin_role.permissions = list(permissions_by_code.values())

            viewer_role = await role_repo.get_by_code("viewer")
            if viewer_role is None:
                viewer_role = await role_repo.create(
                    Role(code="viewer", name="只读用户")
                )
                role_count += 1
            viewer_role.permissions = [
                p for p in permissions_by_code.values() if p.code.endswith(":read")
            ]

            user = await user_repo.get_by_username(settings.ADMIN_USERNAME)
            created = user is None
            if created:
                user = User(
                    username=settings.ADMIN_USERNAME,
                    email=settings.ADMIN_EMAIL,
                    hashed_password=hash_password(settings.ADMIN_PASSWORD),
                    is_superuser=True,
                    is_active=True,
                )
                user.roles = [admin_role]
                await user_repo.create(user)
            else:
                user.is_superuser = True
                user.is_active = True
                if admin_role not in user.roles:
                    user.roles.append(admin_role)
                if reset_password:
                    user.hashed_password = hash_password(settings.ADMIN_PASSWORD)
                    user.password_version += 1
                await user_repo.update(user)
    return permission_count, role_count, created


async def main() -> None:
    parser = argparse.ArgumentParser(description="初始化系统权限和管理员")
    parser.add_argument(
        "--reset-password",
        action="store_true",
        help="使用 ADMIN_PASSWORD 重置管理员密码",
    )
    args = parser.parse_args()
    permission_count, role_count, created = await seed_admin(args.reset_password)
    print(
        f"新建权限: {permission_count}，新建角色: {role_count}，管理员: {'新建' if created else '已存在'}"
    )


if __name__ == "__main__":
    asyncio.run(main())
