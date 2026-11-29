"""Kiểm thử hợp đồng API theo đặc tả OpenAPI (Schemathesis, P1.12).

Chạy Core thật (uvicorn, cổng ngẫu nhiên, luồng riêng) trên CSDL kiểm thử; Schemathesis sinh yêu cầu từ đặc tả cho
MỌI thao tác (đúng và sai lược đồ) rồi kiểm:
- không lỗi máy chủ (5xx) với bất kỳ đầu vào nào;
- phản hồi khớp lược đồ và kiểu nội dung đã khai báo trong OpenAPI;
- dữ liệu sai lược đồ bị từ chối bằng 4xx.
Đăng nhập bằng quản trị viên của một tổ chức kiểm thử riêng ⇒ mọi thao tác ghi/xóa chỉ chạm dữ liệu tổ chức đó (RLS).
Số ví dụ mỗi thao tác: ARGUS_CONTRACT_EXAMPLES (mặc định 6; chạy sâu cục bộ: 50).
"""

from __future__ import annotations

import asyncio
import os
import socket
import threading
import time
import uuid
from collections.abc import Iterator
from types import SimpleNamespace

import httpx
import pytest
import schemathesis
import uvicorn
from argus_api.bootstrap import create_org, create_user
from argus_api.container import Container
from argus_api.main import create_app
from argus_api.settings import Settings
from argus_contracts import Role
from hypothesis import HealthCheck
from hypothesis import settings as hsettings
from schemathesis.checks import not_a_server_error
from schemathesis.specs.openapi.checks import (
    content_type_conformance,
    negative_data_rejection,
    response_schema_conformance,
)

from tests.integration.conftest import PW

pytestmark = pytest.mark.integration

EXAMPLES = int(os.environ.get("ARGUS_CONTRACT_EXAMPLES", "6"))
# Thao tác làm mất phiên của chính bộ kiểm thử (đăng xuất, đổi mật khẩu) — vẫn được kiểm ở test tích hợp riêng
SESSION_KILLERS = r"^/api/v1/auth/(logout|password)$"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _in_thread(coro_factory: object) -> object:
    """Chạy coroutine trong luồng + vòng lặp riêng — không đụng vòng lặp phiên của pytest-asyncio."""
    box: dict[str, object] = {}

    def run() -> None:
        try:
            box["value"] = asyncio.run(coro_factory())  # type: ignore[operator]
        except BaseException as exc:  # chuyển lỗi về luồng gọi
            box["error"] = exc

    t = threading.Thread(target=run)
    t.start()
    t.join()
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box.get("value")


@pytest.fixture(scope="module")
def contract_server(settings: Settings) -> Iterator[SimpleNamespace]:
    from argus_api.db.migrate import upgrade

    try:
        upgrade(settings.database_url)
    except Exception as exc:  # hạ tầng chưa chạy
        pytest.skip(f"PostgreSQL kiểm thử chưa sẵn sàng: {exc}")

    code = f"K{uuid.uuid4().hex[:7].upper()}"

    async def seed() -> None:
        c = Container.build(settings)
        await c.start()
        try:
            o = await create_org(c, code, f"Tổ chức kiểm thử hợp đồng {code}")
            await create_user(
                c, o.id, "admin", "Quản trị hợp đồng", [Role.ORG_ADMIN], PW, must_change=False
            )
        finally:
            await c.stop()

    _in_thread(seed)

    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 60
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            pytest.fail("Core kiểm thử hợp đồng không khởi động được")
        time.sleep(0.1)
    base = f"http://127.0.0.1:{port}"
    r = httpx.post(
        f"{base}/api/v1/auth/login",
        json={"org_code": code, "username": "admin", "password": PW},
        timeout=30,
    )
    assert r.status_code == 200, r.text
    yield SimpleNamespace(
        base_url=base, headers={"Authorization": f"Bearer {r.json()['access_token']}"}
    )
    server.should_exit = True
    thread.join(timeout=30)


@pytest.fixture(scope="module")
def contract_schema(contract_server: SimpleNamespace) -> schemathesis.BaseSchema:
    return schemathesis.openapi.from_url(f"{contract_server.base_url}/api/openapi.json").exclude(
        path_regex=SESSION_KILLERS
    )


schema = schemathesis.pytest.from_fixture("contract_schema")


@schema.parametrize()
@hsettings(
    max_examples=EXAMPLES,
    deadline=None,
    derandomize=True,
    suppress_health_check=list(HealthCheck),
)
def test_api_contract(case: schemathesis.Case, contract_server: SimpleNamespace) -> None:
    case.call_and_validate(
        base_url=contract_server.base_url,
        headers=contract_server.headers,
        checks=[
            not_a_server_error,
            response_schema_conformance,
            content_type_conformance,
            negative_data_rejection,
        ],
        timeout=60,
    )
