"""Cách ly đa tổ chức bằng RLS + nhật ký kiểm toán chống sửa (Phần IV.3, IV.5)."""

import uuid
from types import SimpleNamespace

import httpx
import pytest
from argus_api.bootstrap import create_org
from argus_api.db.models import Site
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from tests.integration.conftest import login, ok


async def test_rls_isolates_organizations(
    ctx: SimpleNamespace, client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    admin = await login(client, org.code, "admin")
    ok(
        await client.post(
            "/api/v1/sites", headers=admin, json={"code": "RLS1", "name": "Điểm thi A"}
        )
    )
    other = await create_org(ctx.c, f"O{uuid.uuid4().hex[:6].upper()}", "Tổ chức khác")
    async with ctx.c.db.session(other.id) as s:
        assert (await s.scalars(select(Site))).all() == []  # tổ chức khác không thấy gì
    async with ctx.c.db.session(org.id) as s:
        assert [x.code for x in (await s.scalars(select(Site))).all()] == ["RLS1"]
    async with ctx.c.db.session(None) as s:  # không đặt ngữ cảnh ⇒ không thấy dữ liệu nghiệp vụ nào
        assert (await s.scalars(select(Site))).all() == []
    with pytest.raises((DBAPIError, ProgrammingError)):
        async with ctx.c.db.session(
            org.id
        ) as s:  # ghi dữ liệu mang org_id của tổ chức khác ⇒ bị chặn
            s.add(Site(org_id=other.id, code="HACK", name="x"))
            await s.flush()


async def test_audit_log_is_append_only_and_tamper_evident(
    ctx: SimpleNamespace, client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    admin = await login(client, org.code, "admin")
    ok(await client.post("/api/v1/sites", headers=admin, json={"code": "AUD1", "name": "x"}))
    auditor = await login(client, org.code, "auditor")
    assert ok(await client.get("/api/v1/audit/verify", headers=auditor))["ok"] is True
    # Tài khoản ứng dụng không được sửa nhật ký
    with pytest.raises((DBAPIError, ProgrammingError)):
        async with ctx.c.db.session(org.id) as s:
            await s.execute(
                text("UPDATE audit_record SET action = 'x' WHERE org_id = :o"), {"o": org.id}
            )
    # Kể cả chủ sở hữu bảng cũng bị trigger chặn
    with pytest.raises(DBAPIError):
        async with ctx.c.db.session(owner=True) as s:
            await s.execute(text("DELETE FROM audit_record WHERE org_id = :o"), {"o": org.id})
    # Kẻ tấn công có quyền DBA tắt trigger để sửa ⇒ chuỗi băm vẫn phát hiện
    async with ctx.c.db.session(owner=True) as s:
        await s.execute(text("ALTER TABLE audit_record DISABLE TRIGGER audit_record_append_only"))
        await s.execute(
            text(
                "UPDATE audit_record SET data = '{\"forged\": true}' WHERE org_id = :o AND seq = 2"
            ),
            {"o": org.id},
        )
        await s.execute(text("ALTER TABLE audit_record ENABLE TRIGGER audit_record_append_only"))
    res = ok(await client.get("/api/v1/audit/verify", headers=auditor))
    assert res["ok"] is False
    assert res["first_bad_seq"] == 2
    assert "sửa" in res["reason"]


async def test_public_key_endpoint(client: httpx.AsyncClient) -> None:
    body = ok(await client.get("/api/v1/audit/public-key"))
    assert "BEGIN PUBLIC KEY" in body["public_key_pem"]
    assert len(body["key_id"]) == 16
