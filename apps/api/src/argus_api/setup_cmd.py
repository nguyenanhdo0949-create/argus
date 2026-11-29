"""Trình thiết lập bản cài on-prem (P7.1) — `argus setup …`.

Bộ cài deploy/onprem/install.sh (Linux) và install.ps1 (Windows) gọi lần lượt:

  argus setup env      sinh tệp .env với bí mật ngẫu nhiên — MỘT lần, trước khi dựng stack
  argus setup models   tải mô hình khuôn mặt từ nguồn chính thức (hoặc chép từ gói offline), kiểm SHA-256
  argus setup init     chờ CSDL → migration → CA Edge → bucket bằng chứng. Idempotent: dịch vụ `setup` của
                       compose chạy lệnh này mỗi lần khởi động, TRƯỚC api/worker (nâng cấp = đổi phiên bản rồi `up`)
  argus setup admin    tạo tổ chức + quản trị viên đầu tiên với mật khẩu tạm dùng một lần (khôi phục: --reset-*)
  argus setup check    kiểm tra cấu hình sau cài đặt: bảo mật, kết nối, RLS, khóa, mô hình

Không có tài khoản mặc định (Phần VII.2): quản trị viên đầu tiên chỉ tạo được bằng lệnh chạy trên máy chủ. ARGUS cố ý
KHÔNG có trang "cài đặt lần đầu" trên web — trang như vậy mở công khai cho tới khi có người dùng nó, ai vào trước làm chủ.

`env` và `models` không đọc cấu hình ARGUS_* (image đặt sẵn ARGUS_ENV=prod, khi chưa có khóa thì Settings từ chối
nạp) nên chạy được trước khi có .env.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import ipaddress
import os
import re
import secrets
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import typer

setup_app = typer.Typer(
    help="Cài đặt on-prem: sinh cấu hình, khởi tạo, quản trị viên đầu tiên, kiểm tra",
    no_args_is_help=True,
)

#: Mô hình khuôn mặt của Core (xác minh danh tính lúc điểm danh, làm mờ khi xuất bằng chứng). Mã băm ghim trùng
#: scripts/models.lock.json (có kiểm thử đối chiếu) — tệp tải về sai băm bị loại, không bao giờ được nạp.
FACE_MODELS: dict[str, tuple[str, tuple[str, ...]]] = {
    "face_detection_yunet_2023mar.onnx": (
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        (
            "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
            "https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx",
        ),
    ),
    "face_recognition_sface_2021dec.onnx": (
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
        (
            "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
            "https://huggingface.co/opencv/face_recognition_sface/resolve/main/face_recognition_sface_2021dec.onnx",
        ),
    ),
}

_HOST_RE = re.compile(
    r"^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$"
)
_EMAIL_RE = re.compile(r"^[^@\s\"']+@[^@\s\"']+\.[^@\s\"']+$")
_ORG_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,31}$")


# ═══════════════════════════════ setup env ═══════════════════════════════
def normalize_host(value: str) -> str:
    """Tên miền (chữ thường, không cổng/giao thức) hoặc địa chỉ IP — từ chối mọi thứ khác."""
    v = value.strip().lower().rstrip(".")
    try:
        return str(ipaddress.ip_address(v.strip("[]")))
    except ValueError:
        pass
    if not _HOST_RE.match(v):
        raise ValueError(
            f"Tên miền/địa chỉ không hợp lệ: {value!r} (chỉ tên máy, không kèm https:// hay cổng)"
        )
    return v


def check_tls(value: str) -> str:
    """internal | email ACME | '/certs/<chứng chỉ> /certs/<khóa>' (tệp trong deploy/onprem/certs)."""
    v = " ".join(value.split())
    if v == "internal" or _EMAIL_RE.match(v):
        return v
    parts = v.split(" ")
    if len(parts) == 2 and all(re.fullmatch(r"/certs/[A-Za-z0-9._-]+", p) for p in parts):
        return v
    raise ValueError(
        "TLS phải là 'internal', email nhận chứng chỉ ACME, hoặc '/certs/<cert.pem> /certs/<key.pem>'"
    )


def origin(scheme: str, host: str, port: int, default: int) -> str:
    h = f"[{host}]" if ":" in host else host
    return f"{scheme}://{h}" if port == default else f"{scheme}://{h}:{port}"


@dataclass(frozen=True)
class EnvOptions:
    domain: str
    tls: str = "internal"
    #: Địa chỉ LAN của máy chủ quảng bá cho WebRTC (ICE) — điện thoại/máy giám thị nhận video qua đây
    lan_hosts: tuple[str, ...] = ()
    http_port: int = 80
    https_port: int = 443
    edge_port: int = 8443
    s3_port: int = 9443
    rtsp_port: int = 8554
    webrtc_udp_port: int = 8189
    #: Mạng frontend của compose; Caddy có IP cố định trong dải này (ARGUS_TRUSTED_PROXIES chỉ tin IP đó)
    subnet: str = "172.31.250.0/24"
    api_workers: int = 4
    version: str = "2.0.0"
    #: Tiền tố image. Mặc định `localhost/argus`: image tự build KHÔNG BAO GIỜ bị `docker pull` nhầm thành
    #: image cùng tên của người khác trên Docker Hub. Dùng registry: ghcr.io/<tổ-chức>/argus
    image_prefix: str = "localhost/argus"
    project: str = "argus"

    def validated(self) -> EnvOptions:
        domain = normalize_host(self.domain)
        hosts: list[str] = []
        for h in (domain, *self.lan_hosts):
            n = normalize_host(h)
            if n not in hosts:
                hosts.append(n)
        ports = (self.http_port, self.https_port, self.edge_port, self.s3_port, self.rtsp_port)
        if any(not 1 <= p <= 65535 for p in (*ports, self.webrtc_udp_port)):
            raise ValueError("Cổng phải trong khoảng 1–65535")
        if len(set(ports)) != len(ports):
            raise ValueError("Các cổng TCP (HTTP, HTTPS, Edge, kho, RTSP) phải khác nhau")
        net = ipaddress.ip_network(self.subnet, strict=True)
        if net.version != 4 or not 16 <= net.prefixlen <= 26:
            raise ValueError("Dải mạng compose phải là IPv4 /16 – /26, vd 172.31.250.0/24")
        if not 1 <= self.api_workers <= 32:
            raise ValueError("Số worker API trong khoảng 1–32")
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", self.project):
            raise ValueError("Tên dự án compose chỉ gồm chữ thường, số, '-', '_'")
        if not re.fullmatch(r"[a-z0-9.:/_-]+", self.image_prefix) or self.image_prefix.endswith(
            "/"
        ):
            raise ValueError("Tiền tố image không hợp lệ")
        return replace(self, domain=domain, lan_hosts=tuple(hosts[1:]), tls=check_tls(self.tls))

    @property
    def proxy_ip(self) -> str:
        return str(ipaddress.ip_network(self.subnet).network_address + 10)

    @property
    def dynamic_range(self) -> str:
        """Nửa trên của dải: Docker chỉ cấp IP động trong đây ⇒ không bao giờ đụng IP cố định của Caddy."""
        net = ipaddress.ip_network(self.subnet)
        return str(list(net.subnets(prefixlen_diff=1))[1])


def render_env(
    opts: EnvOptions,
    token: Callable[[int], bytes] = secrets.token_bytes,
    now: datetime | None = None,
) -> str:
    """Nội dung tệp .env của bản cài. `token` thay được trong kiểm thử (mặc định: CSPRNG của hệ điều hành)."""
    o = opts.validated()

    def hx(
        n: int = 24,
    ) -> str:  # mật khẩu dịch vụ: hex ⇒ an toàn trong URL kết nối, không cần thoát ký tự
        return token(n).hex()

    def b64(n: int = 32) -> str:
        return base64.b64encode(token(n)).decode()

    def urlsafe(n: int = 48) -> str:
        return base64.urlsafe_b64encode(token(n)).rstrip(b"=").decode()

    public = origin("https", o.domain, o.https_port, 443)
    stamp = (now or datetime.now(UTC)).strftime("%Y-%m-%d %H:%M UTC")
    tls = f'"{o.tls}"' if " " in o.tls else o.tls
    lines = [
        "# ═══════════════════════════════════════════════════════════",
        f"#  ARGUS on-prem — sinh bởi `argus setup env` lúc {stamp}",
        "#  TỆP NÀY CHỨA KHÓA GỐC. Sao lưu TÁCH BIỆT khỏi bản sao CSDL (két an toàn/KMS, 2 người giữ).",
        "#  Mất ARGUS_KEK_B64 = mất vĩnh viễn dữ liệu đã mã hóa (họ tên, mẫu sinh trắc, CA của Edge).",
        "#  Không commit, không gửi qua email/chat. Chỉ quản trị máy chủ được đọc (chmod 600).",
        "# ═══════════════════════════════════════════════════════════",
        f"COMPOSE_PROJECT_NAME={o.project}",
        f"ARGUS_VERSION={o.version}",
        f"ARGUS_IMAGE_PREFIX={o.image_prefix}",
        "",
        "# ── Tên miền, TLS, cổng ──",
        f"ARGUS_DOMAIN={o.domain}",
        f"ARGUS_TLS={tls}",
        f"ARGUS_HTTP_PORT={o.http_port}",
        f"ARGUS_HTTPS_PORT={o.https_port}",
        f"ARGUS_EDGE_PORT={o.edge_port}",
        f"ARGUS_S3_PORT={o.s3_port}",
        f"ARGUS_RTSP_PORT={o.rtsp_port}",
        f"ARGUS_WEBRTC_UDP_PORT={o.webrtc_udp_port}",
        f"ARGUS_PUBLIC_URL={public}",
        f"ARGUS_EDGE_URL={origin('https', o.domain, o.edge_port, 443)}",
        f"ARGUS_S3_URL={origin('https', o.domain, o.s3_port, 443)}",
        f"ARGUS_RTSP_URL={origin('rtsp', o.domain, o.rtsp_port, 554)}",
        f"ARGUS_WEBRTC_HOSTS={','.join((o.domain, *o.lan_hosts))}",
        f"ARGUS_SUBNET={o.subnet}",
        f"ARGUS_SUBNET_DYNAMIC={o.dynamic_range}",
        f"ARGUS_PROXY_IP={o.proxy_ip}",
        f"ARGUS_API_WORKERS={o.api_workers}",
        "",
        "# ── Mật khẩu dịch vụ nội bộ (chỉ các container dùng — không ai cần nhớ) ──",
        f"POSTGRES_OWNER_PASSWORD={hx()}",
        f"POSTGRES_APP_PASSWORD={hx()}",
        f"VALKEY_PASSWORD={hx()}",
        f"NATS_CORE_PASSWORD={hx()}",
        f"S3_ACCESS_KEY={hx(10)}",
        f"S3_SECRET_KEY={hx(20)}",
        "",
        "# ── Khóa gốc ──",
        f"ARGUS_JWT_SECRET={urlsafe()}",
        f"ARGUS_KEK_B64={b64()}",
        f"ARGUS_SIGNING_KEY_B64={b64()}",
        f"ARGUS_MEDIA_HOOK_SECRET={hx(32)}",
        "",
    ]
    return "\n".join(lines)


def parse_env(text: str) -> dict[str, str]:
    """Đọc tệp .env đơn giản (KEY=VALUE, bỏ chú thích, gỡ nháp kép bao ngoài) — cho kiểm thử và bộ cài."""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] == '"':
            v = v[1:-1]
        out[k.strip()] = v
    return out


@setup_app.command("env")
def env_cmd(
    domain: str = typer.Option(
        ..., help="Tên miền/IP người dùng gõ vào trình duyệt, vd argus.truong.edu.vn"
    ),
    tls: str = typer.Option(
        "internal", help="internal | email ACME | '/certs/cert.pem /certs/key.pem'"
    ),
    lan_host: list[str] = typer.Option([], help="IP LAN của máy chủ cho WebRTC (lặp lại được)"),
    http_port: int = 80,
    https_port: int = 443,
    edge_port: int = 8443,
    s3_port: int = 9443,
    rtsp_port: int = 8554,
    webrtc_udp_port: int = 8189,
    subnet: str = "172.31.250.0/24",
    api_workers: int = 4,
    version: str = typer.Option("2.0.0", help="Phiên bản image"),
    image_prefix: str = "localhost/argus",
    project: str = "argus",
    out: str = typer.Option("-", help="Tệp đích (mặc định in ra stdout). KHÔNG ghi đè tệp đã có"),
) -> None:
    """Sinh .env cho bản cài on-prem với mọi bí mật ngẫu nhiên (CSPRNG)."""
    try:
        text = render_env(
            EnvOptions(
                domain=domain,
                tls=tls,
                lan_hosts=tuple(lan_host),
                http_port=http_port,
                https_port=https_port,
                edge_port=edge_port,
                s3_port=s3_port,
                rtsp_port=rtsp_port,
                webrtc_udp_port=webrtc_udp_port,
                subnet=subnet,
                api_workers=api_workers,
                version=version,
                image_prefix=image_prefix,
                project=project,
            )
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    if out == "-":
        typer.echo(text, nl=False)
        return
    path = Path(out)
    # Ghi đè .env của một bản cài đang chạy = thay KEK = mất dữ liệu mã hóa ⇒ không có cờ --force ở đây
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    typer.echo(
        f"✓ Đã tạo {path} (chỉ chủ sở hữu đọc được). Sao lưu tệp này TÁCH BIỆT khỏi dữ liệu."
    )


# ═══════════════════════════════ setup models ═══════════════════════════════
def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _http_get(url: str) -> bytes:
    if not url.startswith("https://"):  # chặn file:// và lược đồ lạ (Bandit B310)
        raise ValueError(f"Chỉ tải mô hình qua HTTPS: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "argus-setup/2"})  # noqa: S310 — đã kiểm https ở trên  # nosec B310
    with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310  # nosec B310
        data: bytes = r.read()
    if data.startswith(b"version https://git-lfs"):
        raise RuntimeError("nhận được con trỏ Git LFS thay vì tệp thật")
    return data


def install_models(
    dest: Path, source: Path | None = None, fetch: Callable[[str], bytes] = _http_get
) -> list[tuple[str, str]]:
    """Cài mô hình khuôn mặt vào `dest`; mọi tệp phải khớp SHA-256 ghim sẵn, nếu không thì dừng."""
    dest.mkdir(parents=True, exist_ok=True)
    done: list[tuple[str, str]] = []
    for name, (sha, urls) in FACE_MODELS.items():
        target = dest / name
        if target.exists() and _sha256_file(target) == sha:
            done.append((name, "đã có, đúng mã băm"))
            continue
        if source is not None:
            src = source / name
            if not src.is_file():
                raise FileNotFoundError(f"Không thấy {name} trong {source}")
            data, origin_desc = src.read_bytes(), str(src)
        else:
            data, origin_desc, errors = b"", "", []
            for url in urls:
                try:
                    data, origin_desc = fetch(url), url
                    break
                except Exception as exc:  # thử nguồn dự phòng
                    errors.append(f"{url}: {exc}")
            if not data:
                raise RuntimeError(f"Không tải được {name}: " + " | ".join(errors))
        got = hashlib.sha256(data).hexdigest()
        if got != sha:
            raise ValueError(
                f"{name}: SHA-256 không khớp (nhận {got[:16]}…, cần {sha[:16]}…) — tệp bị sửa hoặc tải hỏng"
            )
        tmp = target.with_name(target.name + ".part")
        tmp.write_bytes(data)
        tmp.replace(target)
        done.append((name, f"đã cài từ {origin_desc}"))
    return done


@setup_app.command("models")
def models_cmd(
    dest: Path = typer.Option(
        Path(os.environ.get("ARGUS_MODELS_DIR", "models")), "--dir", help="Thư mục mô hình"
    ),
    source: Path | None = typer.Option(
        None, "--from", help="Thư mục chứa mô hình có sẵn (gói cài offline)"
    ),
) -> None:
    """Tải (hoặc chép từ gói offline) mô hình khuôn mặt của Core, kiểm SHA-256."""
    try:
        for name, how in install_models(dest, source):
            typer.echo(f"✓ {name} — {how}")
    except (OSError, RuntimeError, ValueError) as exc:
        typer.echo(f"✗ {exc}", err=True)
        raise typer.Exit(1) from exc


# ═══════════════════════════════ setup init ═══════════════════════════════
def ensure_edge_ca(pki_dir: Path, kek: bytes) -> tuple[Any, bool]:
    """Nạp CA của Edge (KEK sai ⇒ lỗi: phát hiện khôi phục nhầm khóa) hoặc tạo mới nếu chưa có."""
    from argus_api.security.edge_ca import CA_CERT, CA_KEY, EdgeCA

    created = not (pki_dir / CA_KEY).exists()
    if created:
        ca = EdgeCA.create(pki_dir, kek)
    else:
        try:
            ca = EdgeCA.load(pki_dir, kek)
        except Exception as exc:
            raise RuntimeError(
                "Không giải mã được khóa CA của Edge bằng ARGUS_KEK_B64 hiện tại — .env không khớp dữ liệu "
                "(khôi phục nhầm tệp khóa?). KHÔNG tạo lại .env: khôi phục đúng .env của bản cài này."
            ) from exc
    # Reverse proxy chạy không đặc quyền chỉ cần ĐỌC chứng chỉ CA công khai để xác minh chứng chỉ client;
    # khóa riêng CA vẫn 0600 và đã mã hóa bằng KEK
    for p, mode in ((pki_dir, 0o755), (pki_dir / CA_CERT, 0o644)):
        with contextlib.suppress(OSError):  # Windows/ổ mạng: dựa vào ACL
            p.chmod(mode)
    return ca, created


def _wait_db(url: str, timeout_s: float) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    async def ping() -> None:
        eng = create_async_engine(url)
        try:
            async with eng.connect() as conn:
                await conn.execute(text("SELECT 1"))
        finally:
            await eng.dispose()

    deadline = time.monotonic() + timeout_s
    while True:
        try:
            asyncio.run(ping())
            return
        except Exception as exc:
            if time.monotonic() > deadline:
                raise RuntimeError(f"CSDL chưa sẵn sàng sau {timeout_s:.0f} s: {exc}") from exc
            time.sleep(2)


@setup_app.command("init")
def init_cmd(wait_s: float = typer.Option(180.0, help="Thời gian tối đa chờ CSDL (giây)")) -> None:
    """Chờ CSDL, chạy migration, khởi tạo CA của Edge, tạo bucket bằng chứng. Chạy lại bao nhiêu lần cũng được."""
    from argus_api.db.migrate import upgrade
    from argus_api.services.storage import Storage
    from argus_api.settings import get_settings

    s = get_settings()
    try:
        _wait_db(s.database_url, wait_s)
        upgrade(s.database_url)
        typer.echo("✓ Lược đồ CSDL đã ở phiên bản mới nhất")
        ca, created = ensure_edge_ca(s.pki_dir, s.kek())
        days = (ca.certificate.not_valid_after_utc - datetime.now(UTC)).days
        typer.echo(f"✓ CA của Edge {'đã tạo' if created else 'đã có'} — còn hạn {days} ngày")
        storage = Storage(s)
        if not asyncio.run(storage.ensure_bucket()):
            raise RuntimeError(f"Không truy cập được kho đối tượng {s.s3_endpoint}")
        typer.echo(f"✓ Kho bằng chứng sẵn sàng (bucket {s.s3_bucket})")
    except RuntimeError as exc:
        typer.echo(f"✗ {exc}", err=True)
        raise typer.Exit(1) from exc


# ═══════════════════════════════ setup admin ═══════════════════════════════
@setup_app.command("admin")
def admin_cmd(
    org_code: str = typer.Option(..., help="Mã tổ chức, vd THPT-NGUYEN-DU"),
    org_name: str = typer.Option(..., help="Tên đầy đủ của tổ chức"),
    username: str = typer.Option("admin", help="Tên đăng nhập của quản trị viên"),
    full_name: str = typer.Option("Quản trị hệ thống", help="Họ tên hiển thị"),
    reset_password: bool = typer.Option(
        False, help="Khôi phục: cấp lại mật khẩu tạm cho tài khoản đã có"
    ),
    reset_mfa: bool = typer.Option(
        False, help="Khôi phục: gỡ xác thực hai lớp (mất thiết bị) — phải cài lại khi đăng nhập"
    ),
) -> None:
    """Tạo tổ chức + quản trị viên đầu tiên. Mật khẩu tạm hiển thị MỘT lần, bắt buộc đổi ở lần đăng nhập đầu."""
    from argus_contracts import Role
    from sqlalchemy import select, update

    from argus_api.bootstrap import create_org, create_user
    from argus_api.container import Container
    from argus_api.db.models import AppUser, RefreshToken
    from argus_api.modules.admin import temp_password
    from argus_api.modules.common import utcnow
    from argus_api.settings import get_settings

    code = org_code.strip().upper()
    if not _ORG_RE.match(code):
        raise typer.BadParameter("Mã tổ chức: 2–32 ký tự IN HOA, số, '-' hoặc '_'")
    settings = get_settings()

    async def run() -> tuple[str, str | None]:
        c = Container.build(settings)
        try:
            org = await create_org(c, code, org_name.strip())
            async with c.db.session(owner=True) as s:
                user = await s.scalar(
                    select(AppUser).where(
                        AppUser.org_id == org.id, AppUser.username == username.lower()
                    )
                )
            if user is None:
                if reset_password or reset_mfa:
                    raise typer.BadParameter(f"Tổ chức {code} không có tài khoản {username}")
                _, pw = await create_user(c, org.id, username, full_name, [Role.ORG_ADMIN])
                return "created", pw
            if not (reset_password or reset_mfa):
                raise typer.BadParameter(
                    f"Tài khoản {username} đã có — dùng --reset-password / --reset-mfa nếu cần khôi phục"
                )
            new_pw: str | None = None
            async with c.db.session(owner=True) as s:
                u = await s.get(AppUser, user.id, with_for_update=True)
                assert u is not None
                if reset_password:
                    new_pw = temp_password()
                    u.password_hash, u.must_change_password = c.passwords.hash(new_pw), True
                    u.failed_logins, u.locked_until = 0, None
                    await s.execute(
                        update(RefreshToken)
                        .where(RefreshToken.user_id == u.id, RefreshToken.revoked_at.is_(None))
                        .values(revoked_at=utcnow())
                    )
                if reset_mfa:
                    u.mfa_enabled, u.mfa_secret_enc = False, None
                await c.audit.append(
                    s,
                    org_id=org.id,
                    actor_type="system",
                    actor_id="setup-cli",
                    action="user.recovered",
                    target_type="app_user",
                    target_id=u.id,
                    data={"password_reset": reset_password, "mfa_reset": reset_mfa},
                )
            return "recovered", new_pw
        finally:
            await c.stop()

    what, pw = asyncio.run(run())
    typer.echo(
        f"✓ {'Đã tạo' if what == 'created' else 'Đã khôi phục'} quản trị viên {username.lower()} — tổ chức {code}"
    )
    typer.echo(f"  Đăng nhập: {settings.public_base_url}/login")
    if pw:
        typer.echo(f"  Mật khẩu tạm (chỉ hiển thị MỘT lần, bắt buộc đổi khi đăng nhập): {pw}")
    if settings.mfa_required_roles:
        typer.echo(
            "  Sau khi đổi mật khẩu, hệ thống yêu cầu cài xác thực hai lớp (ứng dụng TOTP) trước khi dùng."
        )


# ═══════════════════════════════ setup check ═══════════════════════════════
@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    critical: bool = True


async def _checks(settings: Any) -> list[Check]:
    from sqlalchemy import func, select, text

    from argus_api.container import Container
    from argus_api.db.models import AppUser, Organization, RoleGrant

    out: list[Check] = []
    out.append(Check("môi trường production", settings.env == "prod", f"ARGUS_ENV={settings.env}"))
    out.append(
        Check(
            "cookie Secure",
            bool(settings.cookie_secure),
            f"ARGUS_COOKIE_SECURE={settings.cookie_secure}",
        )
    )
    out.append(
        Check(
            "MFA bắt buộc cho vai trò đặc quyền",
            bool(settings.mfa_required_roles),
            ", ".join(settings.mfa_required_roles) or "tắt",
        )
    )
    out.append(
        Check(
            "mTLS cho Edge",
            settings.edge_mtls == "required",
            f"ARGUS_EDGE_MTLS={settings.edge_mtls}",
        )
    )
    secret = settings.media_hook_secret.get_secret_value() if settings.media_hook_secret else ""
    out.append(Check("bí mật hook MediaMTX", len(secret) >= 24, f"{len(secret)} ký tự"))
    proxies = ", ".join(settings.trusted_proxies)
    out.append(
        Check(
            "proxy tin cậy chỉ là Caddy",
            all(p.endswith("/32") or p.endswith("/128") for p in settings.trusted_proxies),
            proxies,
        )
    )

    c = Container.build(settings)
    try:
        # CSDL — owner + phiên bản lược đồ
        try:
            from alembic.script import ScriptDirectory

            from argus_api.db.migrate import alembic_config

            head = ScriptDirectory.from_config(
                alembic_config(settings.database_url)
            ).get_current_head()
            async with c.db.session(owner=True) as s:
                cur = await s.scalar(text("SELECT version_num FROM alembic_version"))
                orgs = int(await s.scalar(select(func.count()).select_from(Organization)) or 0)
                admins = int(
                    await s.scalar(
                        select(func.count())
                        .select_from(RoleGrant)
                        .join(AppUser, AppUser.id == RoleGrant.user_id)
                        .where(RoleGrant.role == "ORG_ADMIN", AppUser.is_active.is_(True))
                    )
                    or 0
                )
                rls = int(
                    await s.scalar(text("SELECT count(*) FROM pg_class WHERE relrowsecurity")) or 0
                )
            out.append(Check("lược đồ CSDL", cur == head, f"{cur} (mới nhất {head})"))
            out.append(Check("bảng có Row-Level Security", rls > 0, f"{rls} bảng"))
            out.append(
                Check(
                    "quản trị viên",
                    admins > 0,
                    f"{orgs} tổ chức, {admins} quản trị viên"
                    + ("" if admins else " — tạo bằng: argus setup admin"),
                    critical=False,
                )
            )
        except Exception as exc:
            out.append(Check("CSDL (owner)", False, str(exc)[:160]))
        # CSDL — tài khoản ứng dụng KHÔNG được vượt RLS
        try:
            async with c.db.app_engine.connect() as conn:
                row = (
                    await conn.execute(
                        text(
                            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
                        )
                    )
                ).one()
            out.append(
                Check(
                    "tài khoản ứng dụng bị RLS ràng buộc",
                    not row[0] and not row[1],
                    f"superuser={row[0]}, bypassrls={row[1]}",
                )
            )
        except Exception as exc:
            out.append(Check("CSDL (ứng dụng)", False, str(exc)[:160]))
        # Valkey
        try:
            ok = bool(c.redis is not None and await c.redis.ping())
            out.append(Check("Valkey", ok, "PONG" if ok else "không phản hồi"))
        except Exception as exc:
            out.append(Check("Valkey", False, str(exc)[:160]))
        # NATS
        try:
            await c.bus.connect()
            out.append(
                Check(
                    "NATS",
                    c.bus.connected or not settings.nats_enabled,
                    "đã kết nối" if c.bus.connected else "không kết nối được",
                )
            )
        except Exception as exc:
            out.append(Check("NATS", False, str(exc)[:160]))
        # Kho đối tượng
        ok = await c.storage.ensure_bucket()
        out.append(
            Check(
                "kho bằng chứng (S3)", ok, f"{settings.s3_endpoint} · bucket {settings.s3_bucket}"
            )
        )
        # CA của Edge
        try:
            from argus_api.security.edge_ca import EdgeCA

            ca = EdgeCA.load(settings.pki_dir, settings.kek())
            days = (ca.certificate.not_valid_after_utc - datetime.now(UTC)).days
            out.append(Check("CA của Edge (giải mã bằng KEK)", days > 30, f"còn {days} ngày"))
        except Exception as exc:
            out.append(
                Check(
                    "CA của Edge (giải mã bằng KEK)",
                    False,
                    f"{type(exc).__name__}: chạy setup init",
                )
            )
        # Mô hình khuôn mặt
        bad = [
            n
            for n, (sha, _) in FACE_MODELS.items()
            if not (settings.models_dir / n).is_file()
            or _sha256_file(settings.models_dir / n) != sha
        ]
        out.append(
            Check(
                "mô hình khuôn mặt",
                not bad,
                "đủ, đúng mã băm"
                if not bad
                else f"thiếu/sai: {', '.join(bad)} — chạy setup models",
                critical=False,
            )
        )
    finally:
        await c.stop()
    return out


@setup_app.command("check")
def check_cmd() -> None:
    """Kiểm tra cấu hình và kết nối sau khi cài. Mã thoát 1 nếu có mục bắt buộc chưa đạt."""
    from argus_api.settings import get_settings

    try:
        settings = get_settings()
    except Exception as exc:
        typer.echo(f"✗ cấu hình không hợp lệ: {exc}", err=True)
        raise typer.Exit(1) from exc
    results = asyncio.run(_checks(settings))
    for r in results:
        mark = "✓" if r.ok else ("✗" if r.critical else "!")
        typer.echo(f"{mark} {r.name:<40} {r.detail}")
    failed = [r for r in results if not r.ok and r.critical]
    typer.echo(
        f"{'✓ Đạt' if not failed else '✗ Chưa đạt'}: {len(results) - len(failed)}/{len(results)} mục bắt buộc"
    )
    raise typer.Exit(1 if failed else 0)
