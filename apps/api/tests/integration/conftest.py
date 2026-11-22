"""Hạ tầng kiểm thử tích hợp: PostgreSQL + S3 thật (docker compose), mỗi test một tổ chức riêng.

Chạy:  docker compose -f infra/compose/dev.yml up -d  &&  uv run pytest apps/api/tests/integration
Tự bỏ qua (skip) nếu hạ tầng chưa chạy.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from argus_api.bootstrap import create_org, create_user
from argus_api.container import Container
from argus_api.main import create_app
from argus_api.settings import Settings
from argus_contracts import Role
from pydantic import SecretStr

ROOT = Path(__file__).resolve().parents[4]
OWNER_URL = "postgresql+asyncpg://argus_owner:argus_owner_dev@127.0.0.1:5432/argus_test"
APP_URL = "postgresql+asyncpg://argus_app:argus_app_dev@127.0.0.1:5432/argus_test"
PW = "Test-Password-2026!"
FACE_IMAGE = ROOT / "legacy" / "v1" / "backend" / "face_db" / "123.jpg"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in str(item.fspath):
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        env="test",
        database_url=OWNER_URL,
        database_app_url=APP_URL,
        valkey_url="redis://:argus_valkey_dev@127.0.0.1:6379/1",
        nats_enabled=False,
        s3_bucket="argus-test",
        argon2_time_cost=1,
        argon2_memory_kib=8192,
        login_rate_limit=10_000,
        edge_activation_rate_limit=10_000,
        models_dir=ROOT / "models",
        jwt_secret=SecretStr("test-jwt-secret-0123456789-abcdefghijklmnop"),
    )


@pytest.fixture(scope="session")
async def ctx(settings: Settings) -> AsyncIterator[SimpleNamespace]:
    from argus_api.db.migrate import upgrade

    try:
        await asyncio.to_thread(upgrade, settings.database_url)
    except Exception as exc:  # hạ tầng chưa chạy
        pytest.skip(f"PostgreSQL kiểm thử chưa sẵn sàng: {exc}")
    c = Container.build(settings)
    app = create_app(settings, container=c)
    await c.start()
    yield SimpleNamespace(app=app, c=c, settings=settings)
    await c.stop()


@pytest.fixture
async def client(ctx: SimpleNamespace) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=ctx.app), base_url="http://test", timeout=120
    ) as cl:
        yield cl


ROLES: dict[str, list[Role]] = {
    "admin": [Role.ORG_ADMIN],
    "coord": [Role.EXAM_COORDINATOR],
    "chief": [Role.CHIEF_PROCTOR],
    "gt1": [Role.PROCTOR],
    "gt2": [Role.PROCTOR],
    "gt3": [Role.PROCTOR],
    "rev1": [Role.REVIEWER],
    "rev2": [Role.REVIEWER],
    "auditor": [Role.AUDITOR],
}


@pytest.fixture
async def org(ctx: SimpleNamespace) -> SimpleNamespace:
    code = f"T{uuid.uuid4().hex[:7].upper()}"
    o = await create_org(ctx.c, code, f"Tổ chức kiểm thử {code}")
    users: dict[str, Any] = {}
    for username, roles in ROLES.items():
        u, _ = await create_user(
            ctx.c, o.id, username, f"Người dùng {username}", roles, PW, must_change=False
        )
        users[username] = u
    return SimpleNamespace(code=code, id=o.id, users=users)


async def login(
    client: httpx.AsyncClient, org_code: str, username: str, password: str = PW
) -> dict[str, str]:
    r = await client.post(
        "/api/v1/auth/login",
        json={"org_code": org_code, "username": username, "password": password},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def ok(r: httpx.Response, status: int | tuple[int, ...] = (200, 201)) -> Any:
    expected = (status,) if isinstance(status, int) else status
    assert r.status_code in expected, (
        f"{r.request.method} {r.request.url.path} → {r.status_code}: {r.text[:800]}"
    )
    return (
        r.json()
        if r.content
        and r.headers.get("content-type", "").startswith(
            ("application/json", "application/problem+json")
        )
        else r.content
    )
