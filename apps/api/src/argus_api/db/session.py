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

OWNER_POOL, OWNER_OVERFLOW = 3, 5
RESERVED_CONNECTIONS = 5  # chừa cho quản trị, migration, giám sát


def app_overflow(pool_size: int) -> int:
    """Kết nối "tràn" của pool ứng dụng. SQLAlchemy ĐÓNG kết nối tràn ngay khi trả về ⇒ tràn lớn (trước đây 2× pool)
    làm Core liên tục mở kết nối mới dưới tải bền (xác thực SCRAM tốn CPU) ⇒ `asyncpg.connect` hết thời gian chờ,
    HTTP 500 (soak test P6.3). Giữ tràn nhỏ: pool đủ lớn cho tải ổn định, tràn chỉ đỡ đột biến ngắn."""
    return pool_size // 2


def max_connections_per_process(pool_size: int) -> int:
    """Số kết nối PostgreSQL tối đa MỘT tiến trình (worker) có thể mở: pool app + tràn, và pool owner."""
    return pool_size + app_overflow(pool_size) + OWNER_POOL + OWNER_OVERFLOW


def pool_budget(workers: int, pool_size: int, max_connections: int) -> tuple[bool, int, int]:
    """→ (vừa ngân sách, tổng cần, cỡ pool lớn nhất vừa ngân sách) cho `workers` tiến trình.

    Load test P6.3 (khi tràn còn là 2× pool): 4 worker × (6×3 + 8) = 104 > max_connections 100 ⇒ `too many clients
    already` (HTTP 500) khi quá tải. Nay mặc định pool 10 ⇒ 4 × 23 = 92 kết nối, vừa max_connections 100.
    """
    need = workers * max_connections_per_process(pool_size)
    room = max_connections - RESERVED_CONNECTIONS
    per_worker = room // max(1, workers) - OWNER_POOL - OWNER_OVERFLOW
    best = max(1, max((p for p in range(1, 201) if p + app_overflow(p) <= per_worker), default=1))
    return need <= room, need, best


class Database:
    def __init__(self, settings: Settings) -> None:
        self.owner_engine: AsyncEngine = create_async_engine(
            settings.database_url,
            pool_pre_ping=True,
            pool_size=OWNER_POOL,
            max_overflow=OWNER_OVERFLOW,
            echo=settings.db_echo,
        )
        self.app_engine: AsyncEngine = create_async_engine(
            settings.database_app_url,
            pool_pre_ping=True,
            pool_size=settings.db_pool_size,
            max_overflow=app_overflow(settings.db_pool_size),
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
