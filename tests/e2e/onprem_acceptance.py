"""Kiểm thử nghiệm thu bản cài on-prem (P7.1) — chạy từ máy quản trị ngay sau khi cài.

    set ARGUS_E2E_PASSWORD=<mật khẩu tạm in ra lúc cài>     (không truyền qua dòng lệnh để khỏi lọt vào lịch sử)
    apps/edge-agent/.venv/Scripts/python tests/e2e/onprem_acceptance.py ^
        --url https://argus.truong.edu.vn --ca deploy/onprem/argus-root-ca.crt ^
        --org THPT-ND --user admin --compose-dir deploy/onprem

Chạy bằng môi trường Python của Edge (cần httpx, cryptography, argus_edge, ffmpeg đi kèm imageio-ffmpeg).
Các bước — mỗi bước in ✓/✗, mã thoát 1 nếu có bước sai:
  1. TLS: chứng chỉ máy chủ xác minh được bằng root CA của bản cài; HTTP → HTTPS
  2. Đăng nhập bằng mật khẩu tạm ⇒ phiên bị hạn chế; đổi mật khẩu; bắt buộc cài MFA (TOTP); đăng nhập lại 2 lớp
  3. Tạo điểm thi, phòng, camera, Edge ⇒ mã kích hoạt
  4. Kích hoạt Edge qua cổng mTLS (CSR — khóa riêng sinh tại chỗ) ⇒ gọi API Edge có chứng chỉ; thiếu chứng chỉ bị từ
     chối; chứng chỉ do CA lạ ký bị cắt ở bắt tay TLS; API Edge qua cổng 443 bị chặn (không giả được header vân tay)
  5. MediaMTX: Edge đẩy luồng RTSP bằng khóa API (hook xác thực qua Core có bí mật chung); khóa sai bị từ chối
  6. Kho bằng chứng: URL ký PUT/GET qua cổng :9443 (chữ ký SigV4 giữ nguyên Host qua Caddy); yêu cầu không ký bị chặn
Mật khẩu mới và bí mật MFA chỉ nằm trong bộ nhớ của tiến trình — không in, không ghi tệp.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import secrets
import ssl
import struct
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import httpx

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((name, ok, detail))
    print(f"{'✓' if ok else '✗'} {name}{' — ' + detail if detail else ''}", flush=True)
    return ok


def totp(secret_b32: str, at: float | None = None, step: int = 30, digits: int = 6) -> str:
    """RFC 6238 (SHA-1, 30 s, 6 chữ số) — giống ứng dụng xác thực trên điện thoại."""
    key = base64.b32decode(secret_b32.upper() + "=" * (-len(secret_b32) % 8))
    mac = hmac.new(key, struct.pack(">Q", int((at or time.time()) // step)), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    return str((struct.unpack(">I", mac[off : off + 4])[0] & 0x7FFFFFFF) % 10**digits).zfill(digits)


def next_window() -> None:
    """Chờ sang khung 30 s kế tiếp — mỗi mã TOTP chỉ dùng một lần."""
    time.sleep(30 - time.time() % 30 + 0.5)


def tls_ctx(ca: Path) -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=str(ca))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def strong_password() -> str:
    return f"Ax9-{secrets.token_urlsafe(18)}"


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--url", required=True, help="ARGUS_PUBLIC_URL, vd https://argus.truong.edu.vn")
    ap.add_argument("--edge-url", help="ARGUS_EDGE_URL (mặc định: cùng máy, cổng 8443)")
    ap.add_argument("--s3-url", help="ARGUS_S3_URL (mặc định: cùng máy, cổng 9443)")
    ap.add_argument("--rtsp-url", help="ARGUS_RTSP_URL (mặc định: rtsp://<máy>:8554)")
    ap.add_argument("--http-url", help="URL HTTP để kiểm chuyển hướng (mặc định http://<máy>)")
    ap.add_argument("--ca", type=Path, required=True, help="argus-root-ca.crt (hoặc CA của đơn vị)")
    ap.add_argument("--org", required=True)
    ap.add_argument("--user", default="admin")
    ap.add_argument(
        "--compose-dir", type=Path, help="Thư mục deploy/onprem — để tạo URL ký thử ở bước 6"
    )
    a = ap.parse_args()

    temp_pw = os.environ.get("ARGUS_E2E_PASSWORD", "")
    if not temp_pw:
        print("Đặt biến ARGUS_E2E_PASSWORD = mật khẩu tạm của quản trị viên", file=sys.stderr)
        return 2
    host = urlsplit(a.url).hostname or "localhost"
    edge_url = a.edge_url or f"https://{host}:8443"
    s3_url = a.s3_url or f"https://{host}:9443"
    rtsp_url = a.rtsp_url or f"rtsp://{host}:8554"
    ctx = tls_ctx(a.ca)
    t0 = time.monotonic()

    # ── 1. TLS ──
    web = httpx.Client(base_url=a.url, verify=ctx, timeout=30, follow_redirects=False)
    r = web.get("/healthz")
    check("TLS + /healthz qua Caddy", r.status_code == 200, f"{r.status_code} {r.text[:40]}")
    if a.http_url:
        r = httpx.get(f"{a.http_url}/login", follow_redirects=False, timeout=10)
        check(
            "HTTP chuyển sang HTTPS",
            r.status_code in (301, 302, 307, 308),
            f"{r.status_code} → {r.headers.get('location')}",
        )
    r = web.get("/login")
    hsts = r.headers.get("strict-transport-security", "")
    csp = r.headers.get("content-security-policy", "")
    check(
        "Console + HSTS + CSP có nonce",
        r.status_code == 200 and "max-age" in hsts and "'nonce-" in csp,
    )

    # ── 2. Đăng nhập, đổi mật khẩu, MFA ──
    r = web.post(
        "/api/v1/auth/login", json={"org_code": a.org, "username": a.user, "password": temp_pw}
    )
    if not check("đăng nhập bằng mật khẩu tạm", r.status_code == 200, str(r.status_code)):
        return 1
    tok = r.json()
    me = tok["user"]
    check("phiên bị hạn chế: bắt buộc đổi mật khẩu", me.get("must_change_password") is True)
    auth = {"Authorization": f"Bearer {tok['access_token']}"}
    r = web.get("/api/v1/sites", headers=auth)
    check("phiên hạn chế không truy cập được dữ liệu", r.status_code == 403, str(r.status_code))
    new_pw = strong_password()
    r = web.post(
        "/api/v1/auth/password",
        headers=auth,
        json={"current_password": temp_pw, "new_password": new_pw},
    )
    check("đổi mật khẩu", r.status_code == 204, str(r.status_code))
    r = web.post(
        "/api/v1/auth/login", json={"org_code": a.org, "username": a.user, "password": new_pw}
    )
    tok = r.json()
    auth = {"Authorization": f"Bearer {tok['access_token']}"}
    check(
        "chưa bật MFA ⇒ vẫn bị hạn chế (vai trò đặc quyền)",
        tok["user"].get("mfa_setup_required") is True,
    )
    check(
        "mật khẩu tạm hết hiệu lực",
        web.post(
            "/api/v1/auth/login", json={"org_code": a.org, "username": a.user, "password": temp_pw}
        ).status_code
        == 401,
    )
    r = web.post("/api/v1/auth/mfa/setup", headers=auth)
    secret = r.json().get("secret", "") if r.status_code == 200 else ""
    check("khởi tạo TOTP", bool(secret), str(r.status_code))
    r = web.post("/api/v1/auth/mfa/enable", headers=auth, json={"code": totp(secret)})
    check("bật MFA", r.status_code == 204, str(r.status_code))
    r = web.post(
        "/api/v1/auth/login", json={"org_code": a.org, "username": a.user, "password": new_pw}
    )
    mfa_token = r.json().get("mfa_token")
    check("đăng nhập ⇒ đòi mã MFA", bool(mfa_token))
    r = web.post(
        "/api/v1/auth/mfa/verify",
        json={"mfa_token": mfa_token, "code": "000000" if totp(secret) != "000000" else "111111"},
    )
    check("mã MFA sai bị từ chối", r.status_code in (401, 422), str(r.status_code))
    next_window()
    r = web.post(
        "/api/v1/auth/login", json={"org_code": a.org, "username": a.user, "password": new_pw}
    )
    r = web.post(
        "/api/v1/auth/mfa/verify",
        json={"mfa_token": r.json().get("mfa_token"), "code": totp(secret)},
    )
    if not check("đăng nhập 2 lớp", r.status_code == 200, str(r.status_code)):
        return 1
    tok = r.json()
    auth = {"Authorization": f"Bearer {tok['access_token']}"}
    flags = tok["user"]
    check(
        "phiên đầy đủ",
        not flags.get("must_change_password") and not flags.get("mfa_setup_required"),
    )

    # ── 3. Hạ tầng thi ──
    tag = uuid.uuid4().hex[:6].upper()
    r = web.post(
        "/api/v1/sites", headers=auth, json={"code": f"DT-{tag}", "name": "Điểm thi nghiệm thu"}
    )
    site = r.json()
    check("tạo điểm thi", r.status_code == 201, str(r.status_code))
    r = web.post(
        "/api/v1/rooms",
        headers=auth,
        json={"site_id": site["id"], "code": f"P-{tag}", "name": "Phòng nghiệm thu"},
    )
    room = r.json()
    check("tạo phòng", r.status_code == 201, str(r.status_code))
    stream = f"acc/{tag.lower()}/front"
    r = web.post(
        "/api/v1/devices",
        headers=auth,
        json={
            "site_id": site["id"],
            "room_id": room["id"],
            "kind": "camera",
            "name": f"cam-{tag}",
            "stream_path": stream,
        },
    )
    check("tạo camera", r.status_code == 201, str(r.status_code))
    r = web.post(
        "/api/v1/edge-nodes",
        headers=auth,
        json={"site_id": site["id"], "name": f"edge-{tag.lower()}", "room_ids": [room["id"]]},
    )
    code = r.json().get("activation_code", "")
    check("tạo Edge ⇒ mã kích hoạt", r.status_code == 201 and bool(code), str(r.status_code))

    # ── 4. Edge qua mTLS ──
    from argus_edge import pki
    from argus_edge.client import CoreClient, CoreRejected, CoreUnavailable

    data = Path(tempfile.mkdtemp(prefix="argus-acc-"))
    key_pem, csr = pki.new_key_and_csr()
    res = CoreClient(edge_url, None, verify=str(a.ca)).activate(code, csr)
    api_key = res["api_key"]
    pki.save(data, key_pem, res["client_cert_pem"], res["ca_cert_pem"])
    check(
        "kích hoạt Edge, nhận chứng chỉ client",
        bool(res.get("client_cert_pem")),
        f"hạn {res.get('cert_not_after')}",
    )
    who = CoreClient(edge_url, api_key, verify=str(a.ca), cert=pki.client_cert(data)).whoami()
    check("API Edge với khóa + chứng chỉ (mTLS)", who.get("name") == f"edge-{tag.lower()}")
    try:
        CoreClient(edge_url, api_key, verify=str(a.ca)).whoami()
        check("thiếu chứng chỉ client bị từ chối", False, "Core vẫn chấp nhận")
    except CoreRejected as exc:
        check("thiếu chứng chỉ client bị từ chối", exc.status in (401, 403), str(exc.status))
    # Chứng chỉ tự ký (không do CA Edge cấp) ⇒ Caddy cắt bắt tay
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    k = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "rogue")])
    now = dt.datetime.now(dt.UTC)
    rogue = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(k.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=1))
        .not_valid_after(now + dt.timedelta(days=1))
        .sign(k, hashes.SHA256())
    )
    (data / "rogue.crt").write_bytes(rogue.public_bytes(serialization.Encoding.PEM))
    (data / "rogue.key").write_bytes(
        k.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    try:
        CoreClient(
            edge_url,
            api_key,
            verify=str(a.ca),
            cert=(str(data / "rogue.crt"), str(data / "rogue.key")),
        ).whoami()
        check("chứng chỉ do CA lạ ký bị cắt ở TLS", False, "vẫn kết nối được")
    except (CoreUnavailable, CoreRejected) as exc:
        check(
            "chứng chỉ do CA lạ ký bị cắt ở TLS",
            isinstance(exc, CoreUnavailable),
            type(exc).__name__,
        )
    fp = hashlib.sha256(
        x509.load_pem_x509_certificate(res["client_cert_pem"].encode()).public_bytes(
            serialization.Encoding.DER
        )
    ).hexdigest()
    r = web.get("/api/v1/edge/whoami", headers={"X-Edge-Key": api_key, "X-Client-Cert-SHA256": fp})
    check(
        "API Edge qua cổng 443 bị chặn (không giả được vân tay)",
        r.status_code == 404,
        str(r.status_code),
    )

    # ── 5. MediaMTX (RTSP publish qua hook Core) ──
    try:
        import imageio_ffmpeg

        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # pragma: no cover
        ffmpeg = ""
        check("ffmpeg", False, str(exc))
    if ffmpeg:
        u = urlsplit(rtsp_url)

        def publish(password: str) -> int:
            url = f"rtsp://edge:{password}@{u.hostname}:{u.port or 554}/{stream}"
            cmd = [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-re",
                "-f",
                "lavfi",
                "-i",
                "testsrc=size=320x240:rate=10",
                "-t",
                "3",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-tune",
                "zerolatency",
                "-f",
                "rtsp",
                "-rtsp_transport",
                "tcp",
                url,
            ]
            return subprocess.run(cmd, capture_output=True, timeout=60, check=False).returncode

        check("Edge đẩy luồng RTSP bằng khóa API (hook Core)", publish(api_key) == 0)
        check("khóa sai bị MediaMTX từ chối", publish("edge_" + secrets.token_hex(16)) != 0)

    # ── 6. Kho bằng chứng qua URL ký ──
    s3 = httpx.Client(verify=ctx, timeout=60)
    r = s3.get(f"{s3_url}/argus-evidence/")
    check("kho không mở cho yêu cầu không ký", r.status_code == 404, str(r.status_code))
    if a.compose_dir:
        key = f"_acceptance/{uuid.uuid4().hex}.bin"
        py = (
            "import json; from argus_api.settings import get_settings; from argus_api.services.storage import Storage; "
            f"s=Storage(get_settings()); print(json.dumps({{'put': s.presign_put('{key}', 'application/octet-stream'), 'get': s.presign_get('{key}')}}))"
        )
        out = subprocess.run(
            ["docker", "compose", "exec", "-T", "api", "python", "-c", py],
            cwd=a.compose_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        try:
            urls = json.loads(out.stdout.strip().splitlines()[-1])
        except (IndexError, json.JSONDecodeError):
            urls = {}
            check("tạo URL ký thử", False, out.stderr[-200:])
        if urls:
            blob = os.urandom(256 * 1024)
            r = s3.put(
                urls["put"], content=blob, headers={"Content-Type": "application/octet-stream"}
            )
            check(
                "PUT qua URL ký :9443 (đường Edge tải bằng chứng)",
                r.status_code == 200,
                str(r.status_code),
            )
            r = s3.get(urls["get"])
            check(
                "GET qua URL ký :9443, nội dung nguyên vẹn",
                r.status_code == 200
                and hashlib.sha256(r.content).digest() == hashlib.sha256(blob).digest(),
                str(r.status_code),
            )
            bad = urls["get"].replace("X-Amz-Signature=", "X-Amz-Signature=0")
            check("URL ký bị sửa bị từ chối", s3.get(bad).status_code == 403)
            subprocess.run(
                [
                    "docker",
                    "compose",
                    "exec",
                    "-T",
                    "api",
                    "python",
                    "-c",
                    f"from argus_api.settings import get_settings; from argus_api.services.storage import Storage; s=Storage(get_settings()); s._client.delete_object(Bucket=s.bucket, Key='{key}')",
                ],
                cwd=a.compose_dir,
                capture_output=True,
                check=False,
            )

    failed = [n for n, ok, _ in RESULTS if not ok]
    print(
        f"\n{'✓ ĐẠT' if not failed else '✗ CHƯA ĐẠT'}: {len(RESULTS) - len(failed)}/{len(RESULTS)} bước · {time.monotonic() - t0:.0f} s"
    )
    for n in failed:
        print(f"  ✗ {n}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
