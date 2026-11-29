"""Tự kiểm thử xâm nhập (P6.1) — mỗi test là một kịch bản tấn công cụ thể, kỳ vọng hệ thống TỪ CHỐI.

Danh mục theo OWASP ASVS L2: V2 xác thực, V3 phiên, V4 kiểm soát truy cập, V5 kiểm tra đầu vào/mã hóa
đầu ra, V13 API, V14 cấu hình. Kết quả tổng hợp trong docs/security/pentest-report.md.
"""

from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import jwt
import pytest
from argus_api.bootstrap import create_org, create_user
from argus_api.settings import Settings
from argus_contracts import EventState, Role
from pydantic import SecretStr

from tests.integration.conftest import PW, login, ok
from tests.integration.helpers import build_exam
from tests.integration.test_edge_flow import EDGE, batch, event


def _b64(d: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()


def _claims(token: str) -> dict[str, Any]:
    body = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


async def _second_org(ctx: SimpleNamespace) -> SimpleNamespace:
    code = f"X{uuid.uuid4().hex[:7].upper()}"
    o = await create_org(ctx.c, code, f"Tổ chức tấn công {code}")
    await create_user(ctx.c, o.id, "admin", "Quản trị B", [Role.ORG_ADMIN], PW, must_change=False)
    await create_user(
        ctx.c, o.id, "coord", "Khảo thí B", [Role.EXAM_COORDINATOR], PW, must_change=False
    )
    return SimpleNamespace(code=code, id=o.id)


# ── V4: cô lập dữ liệu giữa các tổ chức (IDOR) ──
async def test_cross_tenant_access_is_invisible(
    client: httpx.AsyncClient, org: SimpleNamespace, ctx: SimpleNamespace
) -> None:
    ex = await build_exam(client, org, candidates=3)
    other = await _second_org(ctx)
    b_admin, b_coord = (
        await login(client, other.code, "admin"),
        await login(client, other.code, "coord"),
    )
    # Quản trị B cũng không liệt kê được người dùng/thiết bị của A
    assert all(
        u["username"] != "gt1" for u in ok(await client.get("/api/v1/admin/users", headers=b_admin))
    )
    sid, cid, eid = ex.session["id"], ex.candidates[0]["id"], ex.exam["id"]
    for path in (
        f"/api/v1/sessions/{sid}",
        f"/api/v1/sessions/{sid}/seat-plan",
        f"/api/v1/sessions/{sid}/seat-plan.pdf",
        f"/api/v1/candidates/{cid}",
        f"/api/v1/candidates/{cid}/thumbnail",
        f"/api/v1/exams/{eid}",
        f"/api/v1/rooms/{ex.room['id']}",
    ):
        r = await client.get(path, headers=b_coord)
        assert r.status_code == 404, (
            path,
            r.status_code,
        )  # 404 chứ không 403 ⇒ không dò được sự tồn tại
    assert all(s["id"] != sid for s in ok(await client.get("/api/v1/sessions", headers=b_coord)))
    assert ok(await client.get("/api/v1/candidates", headers=b_coord)) == []
    # Ghi chéo tổ chức cũng bị chặn
    r = await client.post(
        f"/api/v1/sessions/{sid}/transitions", headers=b_coord, json={"action": "schedule"}
    )
    assert r.status_code == 404  # khảo thí B có quyền lập lịch nhưng không thấy ca của tổ chức A


# ── V3: nhầm loại token / token giả mạo ──
# Kẻ tấn công cố ý ký bằng khóa yếu/khác thuật toán ⇒ cảnh báo độ dài khóa của PyJWT là chủ đích
@pytest.mark.filterwarnings("ignore::jwt.warnings.InsecureKeyLengthWarning")
async def test_token_type_confusion_and_forgery(
    client: httpx.AsyncClient, org: SimpleNamespace, ctx: SimpleNamespace
) -> None:
    admin = await login(client, org.code, "admin")
    access = admin["Authorization"].split(" ", 1)[1]
    claims = _claims(access)
    # Token người dùng không vào được kênh thí sinh/Edge
    for method, path, body in (
        (
            "POST",
            "/api/v1/telemetry",
            {"events": [{"kind": "heartbeat", "at": datetime.now(UTC).isoformat()}]},
        ),
        ("GET", "/api/v1/exam-client/me", None),
        (
            "POST",
            "/api/v1/edge/events",
            {"edge_node": EDGE, "sent_at": datetime.now(UTC).isoformat(), "events": []},
        ),
    ):
        r = await client.request(method, path, headers=admin, json=body)
        assert r.status_code == 401, (path, r.status_code)
    # Token thí sinh tự chế (đúng khóa ký nhưng sai loại) không vào được API nhân viên
    cand = ctx.c.tokens._issue(
        "candidate",
        {
            "sub": str(uuid.uuid4()),
            "org": str(org.id),
            "ses": str(uuid.uuid4()),
            "sa": str(uuid.uuid4()),
        },
    )
    assert (
        await client.get("/api/v1/sessions", headers={"Authorization": f"Bearer {cand}"})
    ).status_code == 401
    # Khóa Edge giả không vào được API nhân viên lẫn API Edge
    assert (
        await client.get("/api/v1/sessions", headers={"X-Edge-Key": "edge_" + "a" * 40})
    ).status_code == 401
    assert (
        await client.get("/api/v1/edge/config", headers={"X-Edge-Key": "edge_" + "a" * 40})
    ).status_code == 401
    # alg=none, sai khóa ký, hết hạn, sửa nội dung không ký lại
    forged = {
        "none": f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(claims)}.",
        "wrong_key": jwt.encode(claims, "khoa-sai-hoan-toan-0123456789abcdef", algorithm="HS256"),
        "expired": jwt.encode(
            {**claims, "exp": int((datetime.now(UTC) - timedelta(minutes=5)).timestamp())},
            ctx.settings.jwt_secret.get_secret_value(),
            algorithm="HS256",
        ),
        "tampered": ".".join(
            [access.split(".")[0], _b64({**claims, "sub": str(uuid.uuid4())}), access.split(".")[2]]
        ),
        "hs512_confusion": jwt.encode(
            claims, ctx.settings.jwt_secret.get_secret_value(), algorithm="HS512"
        ),
    }
    for name, tok in forged.items():
        r = await client.get("/api/v1/sessions", headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 401, name
    # Refresh token (cookie) dùng làm access token
    r = await client.post(
        "/api/v1/auth/login", json={"org_code": org.code, "username": "admin", "password": PW}
    )
    refresh = r.cookies.get("argus_refresh") or next(iter(r.cookies.values()), "")
    if refresh:
        assert (
            await client.get("/api/v1/sessions", headers={"Authorization": f"Bearer {refresh}"})
        ).status_code == 401


# ── V4: leo thang quyền theo vai trò ──
async def test_vertical_privilege_escalation_is_denied(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    gt1, auditor = await login(client, org.code, "gt1"), await login(client, org.code, "auditor")
    attempts = [
        (
            gt1,
            "POST",
            "/api/v1/admin/users",
            {
                "username": "hacker",
                "full_name": "x",
                "roles": ["ORG_ADMIN"],
                "password": "Very-Strong-Passw0rd!",
            },
        ),
        (gt1, "PUT", "/api/v1/admin/retention", {"data_class": "C4", "days": 9999}),
        (gt1, "GET", "/api/v1/audit", None),
        (
            gt1,
            "POST",
            "/api/v1/exams",
            {"code": "X", "name": "X", "question_count": 1, "option_count": 4},
        ),
        (auditor, "POST", "/api/v1/candidates", {"code": "X1", "full_name": "X"}),
        (auditor, "POST", "/api/v1/sites", {"code": "S9", "name": "S9"}),
    ]
    for headers, method, path, body in attempts:
        r = await client.request(method, path, headers=headers, json=body)
        assert r.status_code in (403, 422), (path, r.status_code)
        assert r.status_code == 403 or method == "PUT", (path, r.status_code, r.text[:200])


# ── V5: chèn thẻ vào PDF biên bản (đầu ra ReportLab) ──
async def test_minutes_pdf_escapes_user_markup(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    ex = await build_exam(client, org, candidates=2)
    room_id, sid = ex.room["id"], ex.session["id"]
    edge = ok(
        await client.post(
            "/api/v1/edge-nodes",
            headers=ex.admin,
            json={"site_id": ex.site["id"], "name": EDGE, "room_ids": [room_id]},
        )
    )
    E = {
        "X-Edge-Key": ok(
            await client.post(
                "/api/v1/edge/activate", json={"activation_code": edge["activation_code"]}
            )
        )["api_key"]
    }
    ok(
        await client.post(
            f"/api/v1/sessions/{sid}/transitions", headers=ex.coord, json={"action": "schedule"}
        )
    )
    chief = await login(client, org.code, "chief")
    ok(
        await client.post(
            f"/api/v1/sessions/{sid}/transitions", headers=chief, json={"action": "start"}
        )
    )
    seat = ex.plan["rooms"][0]["seats"][0]
    ok(
        await client.post(
            "/api/v1/edge/events",
            headers=E,
            json=batch(event(ex.session, room_id, seat, 1, EventState.ACTIVE)),
        )
    )
    gt1 = await login(client, org.code, "gt1")
    inc_id = ok(await client.get("/api/v1/incidents/queue", headers=gt1))[0]["id"]
    evil = "Điểm < 5 & thí sinh <b>nói</b> <link href='javascript:alert(1)'>bấm</link> <unclosed"
    ok(
        await client.post(
            f"/api/v1/incidents/{inc_id}/actions",
            headers=gt1,
            json={"action": "confirm", "notes": evil, "witnessed": True},
        )
    )
    ok(
        await client.post(
            f"/api/v1/incidents/{inc_id}/actions",
            headers=chief,
            json={"action": "confirm", "notes": evil, "witnessed": True},
        )
    )
    rev1 = await login(client, org.code, "rev1")
    ok(
        await client.post(
            f"/api/v1/incidents/{inc_id}/decision",
            headers=rev1,
            json={"sanction": "<img src='x'/> Khiển trách"},
        )
    )
    pdf = await client.get(f"/api/v1/incidents/{inc_id}/minutes.pdf", headers=rev1)
    assert pdf.status_code == 200, pdf.text[
        :300
    ]  # trước P6: dấu "<" trong ghi chú làm ReportLab lỗi 500
    assert pdf.content.startswith(b"%PDF")
    assert (
        b"javascript" not in pdf.content and b"/URI" not in pdf.content
    )  # không sinh liên kết từ thẻ chèn


# ── V14: header bảo mật, CORS ──
async def test_security_headers_and_cors(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/v1/health")
    h = r.headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
    assert (
        "default-src 'none'" in h["content-security-policy"]
        and h["referrer-policy"] == "no-referrer"
    )
    pre = await client.options(
        "/api/v1/auth/login",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert pre.headers.get("access-control-allow-origin") not in ("https://evil.example", "*")
    bad = await client.get(
        "/api/v1/sessions/khong-phai-uuid", headers={"Authorization": "Bearer x"}
    )
    assert bad.headers["content-type"].startswith("application/problem+json")
    assert "Traceback" not in bad.text and "sqlalchemy" not in bad.text.lower()


# ── V13: hook MediaMTX không được thành "máy thử khóa" ──
async def test_media_hook_requires_shared_secret(
    client: httpx.AsyncClient, ctx: SimpleNamespace
) -> None:
    secret = "bi-mat-chung-mediamtx-0123456789"
    token = ctx.c.tokens._issue(
        "media", {"sub": str(uuid.uuid4()), "act": "read", "paths": ["org/cam1"]}, ttl_s=60
    )
    body = {"action": "read", "path": "org/cam1", "token": token}
    old = ctx.c.settings.media_hook_secret
    ctx.c.settings.media_hook_secret = SecretStr(secret)
    try:
        assert (await client.post("/api/v1/media/auth", json=body)).status_code == 401
        assert (await client.post("/api/v1/media/auth?k=sai", json=body)).status_code == 401
        assert (await client.post(f"/api/v1/media/auth?k={secret}", json=body)).status_code == 200
        bad = {**body, "token": token[:-4] + "AAAA"}
        assert (await client.post(f"/api/v1/media/auth?k={secret}", json=bad)).status_code == 401
    finally:
        ctx.c.settings.media_hook_secret = old


# ── V2: khóa tài khoản khi dò mật khẩu ──
async def test_bruteforce_locks_account_even_with_right_password(
    client: httpx.AsyncClient, org: SimpleNamespace, ctx: SimpleNamespace
) -> None:
    for _ in range(ctx.settings.lockout_threshold):
        r = await client.post(
            "/api/v1/auth/login",
            json={"org_code": org.code, "username": "gt3", "password": "sai-mat-khau"},
        )
        assert r.status_code == 401
    r = await client.post(
        "/api/v1/auth/login", json={"org_code": org.code, "username": "gt3", "password": PW}
    )
    assert r.status_code == 401 and "tạm khóa" in r.text
    # Thông báo lỗi giống nhau cho tên đăng nhập không tồn tại (không dò được tài khoản)
    a = await client.post(
        "/api/v1/auth/login",
        json={"org_code": org.code, "username": "khong-ton-tai", "password": "x"},
    )
    b = await client.post(
        "/api/v1/auth/login", json={"org_code": org.code, "username": "gt2", "password": "x"}
    )
    assert a.status_code == b.status_code == 401 and a.json()["detail"] == b.json()["detail"]


# ── V14: cấu hình production từ chối mặc định nguy hiểm ──
def test_prod_settings_reject_dev_defaults() -> None:
    keys = {
        "env": "prod",
        "kek_b64": base64.b64encode(b"k" * 32).decode(),
        "signing_key_b64": base64.b64encode(b"s" * 32).decode(),
        "jwt_secret": SecretStr("prod-secret-0123456789-abcdefghijklmnopqrstuvwxyz"),
        "cookie_secure": True,
        "media_hook_secret": SecretStr("m" * 32),
    }
    with pytest.raises(ValueError, match="mặc định của môi trường dev"):
        Settings(_env_file=None, **keys)  # type: ignore[call-arg]
    with pytest.raises(ValueError, match="MEDIA_HOOK_SECRET"):
        Settings(_env_file=None, **{**keys, "media_hook_secret": None})  # type: ignore[call-arg]
    good = Settings(
        _env_file=None,  # type: ignore[call-arg]
        **keys,
        database_url="postgresql+asyncpg://owner:Str0ng@db:5432/argus",
        database_app_url="postgresql+asyncpg://app:Str0ng@db:5432/argus",
        valkey_url="redis://:Str0ng@valkey:6379/0",
        nats_url="nats://core:Str0ng@nats:4222",
        s3_access_key=SecretStr("prodaccess"),
        s3_secret_key=SecretStr("prodsecret-0123456789"),
    )
    assert good.env == "prod"


# ── V6/V7: mật khẩu tạm và MFA bắt buộc được CHẶN PHÍA MÁY CHỦ (không chỉ giao diện) ──
async def test_temporary_password_restricts_session_server_side(
    client: httpx.AsyncClient, org: SimpleNamespace, ctx: SimpleNamespace
) -> None:
    await create_user(
        ctx.c, org.id, "tamthoi", "Mật khẩu tạm", [Role.PROCTOR], PW, must_change=True
    )
    h = await login(client, org.code, "tamthoi")
    me = ok(await client.get("/api/v1/auth/me", headers=h))
    assert me["must_change_password"] is True
    r = await client.get("/api/v1/incidents", headers=h)
    assert r.status_code == 403 and "đổi mật khẩu" in r.text
    new_pw = "Mat-khau-moi-rat-manh-2026!"
    ok(
        await client.post(
            "/api/v1/auth/password",
            headers=h,
            json={"current_password": PW, "new_password": new_pw},
        ),
        204,
    )
    h2 = await login(client, org.code, "tamthoi", new_pw)
    assert (await client.get("/api/v1/incidents", headers=h2)).status_code == 200


async def test_mfa_policy_restricts_privileged_roles_until_enrolled(
    client: httpx.AsyncClient, org: SimpleNamespace, ctx: SimpleNamespace
) -> None:
    import pyotp

    old = ctx.c.settings.mfa_required_roles
    ctx.c.settings.mfa_required_roles = ["ORG_ADMIN"]
    try:
        h = await login(client, org.code, "admin")
        assert ok(await client.get("/api/v1/auth/me", headers=h))["mfa_setup_required"] is True
        r = await client.get("/api/v1/admin/users", headers=h)
        assert r.status_code == 403 and "xác thực hai lớp" in r.text
        # Vai trò ngoài chính sách không bị ảnh hưởng
        assert (
            await client.get("/api/v1/incidents", headers=await login(client, org.code, "gt1"))
        ).status_code == 200
        setup = ok(await client.post("/api/v1/auth/mfa/setup", headers=h))
        ok(
            await client.post(
                "/api/v1/auth/mfa/enable",
                headers=h,
                json={"code": pyotp.TOTP(setup["secret"]).now()},
            ),
            204,
        )
        # Đăng nhập lại: cần mã OTP, sau đó phiên đầy đủ quyền
        r = await client.post(
            "/api/v1/auth/login", json={"org_code": org.code, "username": "admin", "password": PW}
        )
        mfa_token = r.json()["mfa_token"]
        tok = ok(
            await client.post(
                "/api/v1/auth/mfa/verify",
                json={"mfa_token": mfa_token, "code": pyotp.TOTP(setup["secret"]).now()},
            )
        )
        assert "rst" not in _claims(tok["access_token"])
        assert (
            await client.get(
                "/api/v1/admin/users", headers={"Authorization": f"Bearer {tok['access_token']}"}
            )
        ).status_code == 200
    finally:
        ctx.c.settings.mfa_required_roles = old
