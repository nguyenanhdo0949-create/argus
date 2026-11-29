from types import SimpleNamespace

import httpx
import pyotp

from tests.integration.conftest import PW, login, ok


async def test_login_me_and_permissions(client: httpx.AsyncClient, org: SimpleNamespace) -> None:
    r = await client.post(
        "/api/v1/auth/login", json={"org_code": org.code, "username": "coord", "password": PW}
    )
    body = ok(r)
    assert body["token_type"] == "bearer"
    assert "argus_rt" in r.cookies
    me = ok(
        await client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"}
        )
    )
    assert me["username"] == "coord"
    assert "exam.plan" in me["permissions"]
    assert "live.view" not in me["permissions"]


async def test_unauthenticated_and_forbidden(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    assert (await client.get("/api/v1/sites")).status_code == 401
    gt = await login(client, org.code, "gt1")
    r = await client.post("/api/v1/sites", headers=gt, json={"code": "X", "name": "x"})
    assert r.status_code == 403
    assert r.headers["content-type"].startswith("application/problem+json")


async def test_progressive_lockout_and_unlock(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    for _ in range(5):
        r = await client.post(
            "/api/v1/auth/login",
            json={"org_code": org.code, "username": "gt2", "password": "sai-mat-khau-123"},
        )
        assert r.status_code == 401
    r = await client.post(
        "/api/v1/auth/login", json={"org_code": org.code, "username": "gt2", "password": PW}
    )
    assert r.status_code == 401
    assert "tạm khóa" in r.json()["detail"]
    admin = await login(client, org.code, "admin")
    ok(await client.post(f"/api/v1/admin/users/{org.users['gt2'].id}/unlock", headers=admin))
    await login(client, org.code, "gt2")


async def test_same_error_for_unknown_user_and_wrong_password(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    a = await client.post(
        "/api/v1/auth/login",
        json={"org_code": org.code, "username": "khong-ton-tai", "password": "x"},
    )
    b = await client.post(
        "/api/v1/auth/login", json={"org_code": org.code, "username": "rev1", "password": "x"}
    )
    assert a.status_code == b.status_code == 401
    assert a.json()["detail"] == b.json()["detail"]


async def test_refresh_rotation_and_reuse_detection(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    r = await client.post(
        "/api/v1/auth/login", json={"org_code": org.code, "username": "chief", "password": PW}
    )
    rt1 = r.cookies["argus_rt"]
    client.cookies.clear()
    r2 = await client.post("/api/v1/auth/refresh", headers={"Cookie": f"argus_rt={rt1}"})
    ok(r2)
    rt2 = r2.cookies["argus_rt"]
    assert rt2 != rt1
    client.cookies.clear()
    # Kẻ gian dùng lại token cũ từ trình duyệt khác ⇒ phát hiện dùng lại, thu hồi cả họ
    reuse = await client.post(
        "/api/v1/auth/refresh", headers={"Cookie": f"argus_rt={rt1}", "User-Agent": "attacker/1.0"}
    )
    assert reuse.status_code == 401
    assert "thu hồi" in reuse.json()["detail"]
    client.cookies.clear()
    # Toàn bộ "họ" token đã bị thu hồi ⇒ token mới nhất cũng vô hiệu
    assert (
        await client.post("/api/v1/auth/refresh", headers={"Cookie": f"argus_rt={rt2}"})
    ).status_code == 401


async def test_refresh_lost_response_race_is_recovered(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    """Tải lại trang đúng lúc đang làm mới: phản hồi (cookie mới) bị mất ⇒ trình duyệt gửi lại token
    cũ trong ân hạn ⇒ Core tiếp tục chuỗi thay vì đăng xuất người dùng; sau đó token cũ hết hiệu lực."""
    r = await client.post(
        "/api/v1/auth/login", json={"org_code": org.code, "username": "chief", "password": PW}
    )
    rt1 = r.cookies["argus_rt"]
    client.cookies.clear()
    lost = ok(await client.post("/api/v1/auth/refresh", headers={"Cookie": f"argus_rt={rt1}"}))
    assert lost["access_token"]
    client.cookies.clear()
    again = await client.post("/api/v1/auth/refresh", headers={"Cookie": f"argus_rt={rt1}"})
    ok(again)
    rt3 = again.cookies["argus_rt"]
    client.cookies.clear()
    ok(await client.post("/api/v1/auth/refresh", headers={"Cookie": f"argus_rt={rt3}"}))
    client.cookies.clear()
    # Token cũ giờ có kế nhiệm đã được dùng ⇒ không còn là tranh chấp vô hại ⇒ thu hồi cả họ
    assert (
        await client.post("/api/v1/auth/refresh", headers={"Cookie": f"argus_rt={rt1}"})
    ).status_code == 401


async def test_mfa_setup_enable_and_login(client: httpx.AsyncClient, org: SimpleNamespace) -> None:
    h = await login(client, org.code, "rev1")
    setup = ok(await client.post("/api/v1/auth/mfa/setup", headers=h))
    totp = pyotp.TOTP(setup["secret"])
    assert (
        await client.post(
            "/api/v1/auth/mfa/enable",
            headers=h,
            json={"code": "000000" if totp.now() != "000000" else "111111"},
        )
    ).status_code == 422
    ok(await client.post("/api/v1/auth/mfa/enable", headers=h, json={"code": totp.now()}), 204)
    step1 = ok(
        await client.post(
            "/api/v1/auth/login", json={"org_code": org.code, "username": "rev1", "password": PW}
        )
    )
    assert step1["mfa_required"] is True
    final = ok(
        await client.post(
            "/api/v1/auth/mfa/verify", json={"mfa_token": step1["mfa_token"], "code": totp.now()}
        )
    )
    assert final["user"]["mfa_enabled"] is True


async def test_password_policy_and_change(client: httpx.AsyncClient, org: SimpleNamespace) -> None:
    h = await login(client, org.code, "gt3")
    weak = await client.post(
        "/api/v1/auth/password",
        headers=h,
        json={"current_password": PW, "new_password": "admin12345"},
    )
    assert weak.status_code == 422
    ok(
        await client.post(
            "/api/v1/auth/password",
            headers=h,
            json={"current_password": PW, "new_password": "Mot-Mat-Khau-Rat-Manh-2027"},
        ),
        204,
    )
    await login(client, org.code, "gt3", "Mot-Mat-Khau-Rat-Manh-2027")


async def test_security_headers_present(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/v1/version")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"
