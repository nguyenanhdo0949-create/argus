"""`argus setup admin` (P7.1): quản trị viên đầu tiên, chống tạo trùng, khôi phục mật khẩu/MFA có kiểm toán."""

from __future__ import annotations

import asyncio
import re
import uuid
from datetime import timedelta

import pytest
from argus_api.container import Container
from argus_api.settings import Settings
from sqlalchemy import select
from typer.testing import CliRunner

PW_RE = re.compile(r"chỉ hiển thị MỘT lần[^:]*: (\S+)")


@pytest.fixture
def cli(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> CliRunner:
    from argus_api.db.migrate import upgrade

    try:
        upgrade(settings.database_url)
    except Exception as exc:  # hạ tầng chưa chạy
        pytest.skip(f"PostgreSQL kiểm thử chưa sẵn sàng: {exc}")
    monkeypatch.setattr("argus_api.settings.get_settings", lambda: settings)
    return CliRunner()


def _state(settings: Settings, code: str) -> dict[str, object]:
    from argus_api.db.models import AppUser, AuditRecord, Organization, RefreshToken, RoleGrant

    async def run() -> dict[str, object]:
        c = Container.build(settings)
        try:
            async with c.db.session(owner=True) as s:
                org = await s.scalar(select(Organization).where(Organization.code == code))
                assert org is not None
                user = await s.scalar(select(AppUser).where(AppUser.org_id == org.id))
                assert user is not None
                roles = (
                    await s.scalars(select(RoleGrant.role).where(RoleGrant.user_id == user.id))
                ).all()
                live = (
                    await s.scalars(
                        select(RefreshToken.id).where(
                            RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)
                        )
                    )
                ).all()
                actions = (
                    await s.scalars(select(AuditRecord.action).where(AuditRecord.org_id == org.id))
                ).all()
                return {
                    "org": org,
                    "user": user,
                    "roles": list(roles),
                    "live_tokens": len(live),
                    "actions": list(actions),
                }
        finally:
            await c.stop()

    return asyncio.run(run())


def _add_session_and_mfa(settings: Settings, code: str) -> None:
    from argus_api.db.models import AppUser, Organization, RefreshToken
    from argus_api.modules.common import utcnow

    async def run() -> None:
        c = Container.build(settings)
        try:
            async with c.db.session(owner=True) as s:
                org = await s.scalar(select(Organization).where(Organization.code == code))
                assert org is not None
                user = await s.scalar(select(AppUser).where(AppUser.org_id == org.id))
                assert user is not None
                user.mfa_enabled, user.mfa_secret_enc = True, b"\x01" * 32
                s.add(
                    RefreshToken(
                        org_id=org.id,
                        user_id=user.id,
                        family_id=uuid.uuid4(),
                        token_hash=uuid.uuid4().bytes,
                        issued_at=utcnow(),
                        expires_at=utcnow() + timedelta(days=1),
                    )
                )
        finally:
            await c.stop()

    asyncio.run(run())


def test_first_admin_then_refuse_duplicate_then_recover(cli: CliRunner, settings: Settings) -> None:
    from argus_api.cli import app

    code = f"T-{uuid.uuid4().hex[:8].upper()}"
    args = [
        "setup",
        "admin",
        "--org-code",
        code,
        "--org-name",
        "Trường kiểm thử cài đặt",
        "--username",
        "Admin",
    ]
    r = cli.invoke(app, args)
    assert r.exit_code == 0, r.output
    m = PW_RE.search(r.output)
    assert m, r.output
    first_pw = m.group(1)

    st = _state(settings, code)
    user = st["user"]
    assert user.username == "admin"  # type: ignore[attr-defined]
    assert user.must_change_password is True  # type: ignore[attr-defined]
    assert st["roles"] == ["ORG_ADMIN"]
    c = Container.build(settings)
    assert c.passwords.verify(user.password_hash, first_pw)  # type: ignore[attr-defined]

    # Chạy lại cùng lệnh: KHÔNG tạo thêm, KHÔNG đổi mật khẩu
    r = cli.invoke(app, args)
    assert r.exit_code != 0
    assert PW_RE.search(r.output) is None

    # Khôi phục: mật khẩu tạm mới, thu hồi phiên đang mở, gỡ MFA — có ghi kiểm toán
    _add_session_and_mfa(settings, code)
    r = cli.invoke(app, [*args, "--reset-password", "--reset-mfa"])
    assert r.exit_code == 0, r.output
    m = PW_RE.search(r.output)
    assert m and m.group(1) != first_pw
    st = _state(settings, code)
    user = st["user"]
    assert user.mfa_enabled is False and user.mfa_secret_enc is None  # type: ignore[attr-defined]
    assert user.must_change_password is True  # type: ignore[attr-defined]
    assert st["live_tokens"] == 0
    assert c.passwords.verify(user.password_hash, m.group(1))  # type: ignore[attr-defined]
    assert {"org.created", "user.created", "user.recovered"} <= set(st["actions"])  # type: ignore[arg-type]


def test_recover_unknown_account_and_bad_org_code(cli: CliRunner) -> None:
    from argus_api.cli import app

    code = f"T-{uuid.uuid4().hex[:8].upper()}"
    r = cli.invoke(
        app,
        [
            "setup",
            "admin",
            "--org-code",
            code,
            "--org-name",
            "X",
            "--username",
            "nobody",
            "--reset-password",
        ],
    )
    assert r.exit_code != 0
    r = cli.invoke(app, ["setup", "admin", "--org-code", "bad code!", "--org-name", "X"])
    assert r.exit_code != 0
