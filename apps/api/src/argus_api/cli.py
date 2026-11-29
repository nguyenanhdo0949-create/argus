"""CLI quản trị ARGUS Core.

uv run argus keys generate                 # sinh khóa bí mật cho .env
uv run argus db upgrade                    # chạy migration
uv run argus org create DEMO "Trường Demo"
uv run argus user create --org DEMO --username admin --full-name "Quản trị" --role ORG_ADMIN
uv run argus edge create --org DEMO --name edge-a101 --room A101
uv run argus seed demo                     # dữ liệu mẫu (chỉ môi trường dev)
uv run argus serve                         # chạy API
uv run argus worker                        # chạy worker nền
argus setup env|models|init|admin|check    # bản cài on-prem (deploy/onprem) — xem setup_cmd.py
"""

from __future__ import annotations

import asyncio
import base64
import os
import secrets

import typer
from argus_contracts import Role

from argus_api.container import Container
from argus_api.settings import get_settings
from argus_api.setup_cmd import setup_app

app = typer.Typer(help="ARGUS — công cụ quản trị Core", no_args_is_help=True)
keys_app = typer.Typer(help="Khóa bí mật")
db_app = typer.Typer(help="Cơ sở dữ liệu")
org_app = typer.Typer(help="Tổ chức")
user_app = typer.Typer(help="Người dùng")
edge_app = typer.Typer(help="Thiết bị biên")
seed_app = typer.Typer(help="Dữ liệu mẫu")
for sub, name in (
    (setup_app, "setup"),
    (keys_app, "keys"),
    (db_app, "db"),
    (org_app, "org"),
    (user_app, "user"),
    (edge_app, "edge"),
    (seed_app, "seed"),
):
    app.add_typer(sub, name=name)


@keys_app.command("generate")
def keys_generate() -> None:
    """In ra 3 khóa ngẫu nhiên — dán vào file .env (KHÔNG commit)."""
    typer.echo(f"ARGUS_JWT_SECRET={secrets.token_urlsafe(48)}")
    typer.echo(f"ARGUS_KEK_B64={base64.b64encode(os.urandom(32)).decode()}")
    typer.echo(f"ARGUS_SIGNING_KEY_B64={base64.b64encode(os.urandom(32)).decode()}")


@keys_app.command("edge-ca-init")
def keys_edge_ca_init() -> None:
    """Khởi tạo CA nội bộ cấp chứng chỉ client cho Edge (mTLS). Khóa riêng CA mã hóa bằng KEK."""
    from argus_api.security.edge_ca import CA_CERT, EdgeCA

    s = get_settings()
    ca = EdgeCA.create(s.pki_dir, s.kek())
    typer.echo(f"✓ Đã tạo CA tại {s.pki_dir} — cấu hình reverse proxy tin {s.pki_dir / CA_CERT}")
    typer.echo(ca.ca_pem)


@keys_app.command("edge-ca-show")
def keys_edge_ca_show() -> None:
    """In chứng chỉ CA (công khai) để cấu hình trusted_ca_cert_file của reverse proxy."""
    from argus_api.security.edge_ca import EdgeCA

    s = get_settings()
    typer.echo(EdgeCA.load(s.pki_dir, s.kek()).ca_pem)


@db_app.command("upgrade")
def db_upgrade(revision: str = "head") -> None:
    from argus_api.db.migrate import upgrade

    upgrade(get_settings().database_url, revision)
    typer.echo("✓ Đã cập nhật lược đồ CSDL")


@org_app.command("create")
def org_create(code: str, name: str) -> None:
    from argus_api.bootstrap import create_org

    async def _run() -> None:
        c = Container.build(get_settings())
        org = await create_org(c, code, name)
        typer.echo(f"✓ Tổ chức {org.code} ({org.id})")
        await c.db.dispose()

    asyncio.run(_run())


@user_app.command("create")
def user_create(
    org: str = typer.Option(..., help="Mã tổ chức"),
    username: str = typer.Option(...),
    full_name: str = typer.Option(...),
    role: list[Role] = typer.Option([Role.ORG_ADMIN]),
    password: str | None = typer.Option(
        None, help="Bỏ trống để sinh mật khẩu tạm (bắt buộc đổi khi đăng nhập)"
    ),
) -> None:
    from sqlalchemy import select

    from argus_api.bootstrap import create_user
    from argus_api.db.models import Organization

    async def _run() -> None:
        c = Container.build(get_settings())
        async with c.db.session(owner=True) as s:
            o = await s.scalar(select(Organization).where(Organization.code == org.upper()))
        if o is None:
            raise typer.BadParameter("Không có tổ chức này")
        if password:
            errors = c.passwords.policy_errors(password, username)
            if errors:
                raise typer.BadParameter("; ".join(errors))
        user, pw = await create_user(c, o.id, username, full_name, role, password)
        typer.echo(f"✓ Người dùng {user.username} — vai trò {', '.join(r.value for r in role)}")
        if not password:
            typer.echo(f"  Mật khẩu tạm (chỉ hiển thị một lần): {pw}")
        await c.db.dispose()

    asyncio.run(_run())


@edge_app.command("create")
def edge_create(
    org: str = typer.Option(...), name: str = typer.Option(...), room: list[str] = typer.Option([])
) -> None:
    from sqlalchemy import select

    from argus_api.bootstrap import create_edge, first_site
    from argus_api.db.models import Organization, Room

    async def _run() -> None:
        c = Container.build(get_settings())
        async with c.db.session(owner=True) as s:
            o = await s.scalar(select(Organization).where(Organization.code == org.upper()))
            if o is None:
                raise typer.BadParameter("Không có tổ chức này")
            rooms = (
                await s.scalars(
                    select(Room).where(
                        Room.org_id == o.id, Room.code.in_([r.upper() for r in room])
                    )
                )
            ).all()
        site = await first_site(c, o.id)
        if site is None:
            raise typer.BadParameter("Tổ chức chưa có điểm thi")
        node, code = await create_edge(c, o.id, site.id, name, [r.id for r in rooms])
        typer.echo(f"✓ Edge {node.name} — mã kích hoạt (24 giờ, dùng một lần): {code}")
        await c.db.dispose()

    asyncio.run(_run())


@seed_app.command("demo")
def seed_demo() -> None:
    """Tạo dữ liệu mô phỏng (tên thí sinh tổng hợp ngẫu nhiên, KHÔNG phải người thật)."""
    settings = get_settings()
    if settings.env == "prod":
        raise typer.BadParameter("Không seed dữ liệu demo trên production")
    from argus_api.seed import seed_demo as _seed

    asyncio.run(_seed(settings))


@app.command("serve")
def serve(
    host: str = "127.0.0.1", port: int = 8000, reload: bool = False, workers: int = 1
) -> None:
    import os

    import uvicorn

    os.environ["ARGUS_WORKERS"] = str(
        workers
    )  # worker con kế thừa ⇒ kiểm tra ngân sách kết nối CSDL lúc khởi động
    uvicorn.run(
        "argus_api.main:app_factory",
        factory=True,
        host=host,
        port=port,
        reload=reload,
        workers=workers,
        # ARGUS tự xử lý X-Forwarded-* theo ARGUS_TRUSTED_PROXIES (security/proxy.py) — uvicorn ghi đè
        # `client` sẽ làm mất IP kết nối trực tiếp cần cho kiểm tra mTLS
        proxy_headers=False,
        server_header=False,
    )


@app.command("worker")
def worker() -> None:
    from argus_api.logging import configure_logging
    from argus_api.worker import run_worker

    settings = get_settings()
    configure_logging(settings.env)
    asyncio.run(run_worker(Container.build(settings)))


if __name__ == "__main__":
    app()
