"""Kết nối CSDL hai vai trò + ngữ cảnh tổ chức cho Row-Level Security.

- `owner`: tài khoản sở hữu bảng — chỉ dùng cho migration, CLI và vài tra cứu hệ thống
  (đăng nhập, xác thực thiết bị) vốn cần đọc trước khi biết tổ chức.
- `app`: tài khoản ứng dụng — mọi request nghiệp vụ; mỗi giao dịch đặt `app.org_id`
  bằng `set_config(..., true)` (chỉ có hiệu lực trong giao dịch) nên không thể rò rỉ
  ngữ cảnh giữa các request dùng chung kết nối trong pool.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from argus_api.settings import Settings


class Database:
    def __init__(self, settings: Settings) -> None:
        self.owner_engine: AsyncEngine = create_async_engine(
            settings.database_url,
            pool_pre_ping=True,
            pool_size=3,
            max_overflow=5,
            echo=settings.db_echo,
        )
        self.app_engine: AsyncEngine = create_async_engine(
            settings.database_app_url,
            pool_pre_ping=True,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_pool_size * 2,
            echo=settings.db_echo,
        )

    @asynccontextmanager
    async def session(
        self, org_id: uuid.UUID | None = None, *, platform: bool = False, owner: bool = False
    ) -> AsyncIterator[AsyncSession]:
        """Mở một giao dịch; commit khi khối lệnh kết thúc bình thường, rollback khi có lỗi."""
        engine = self.owner_engine if owner else self.app_engine
        async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
            if not owner:
                await session.execute(
                    text(
                        "SELECT set_config('app.org_id', :org, true), set_config('app.is_platform', :plat, true)"
                    ),
                    {"org": str(org_id) if org_id else "", "plat": "on" if platform else "off"},
                )
            yield session

    async def dispose(self) -> None:
        await self.owner_engine.dispose()
        await self.app_engine.dispose()
