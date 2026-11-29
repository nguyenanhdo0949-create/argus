"""Trình thiết lập on-prem (P7.1): sinh .env, cài mô hình, và cấu hình compose + .env ⇒ Settings prod hợp lệ."""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import itertools
import json
import re
from pathlib import Path

import pytest
import yaml
from argus_api import setup_cmd
from argus_api.settings import Settings
from argus_api.setup_cmd import EnvOptions, install_models, parse_env, render_env

ROOT = Path(__file__).resolve().parents[4]
COMPOSE = ROOT / "deploy" / "onprem" / "compose.yml"


def counter_token():
    """Nguồn byte xác định (kiểm thử) — mỗi lần gọi khác nhau để phát hiện bí mật bị dùng lại."""
    c = itertools.count(1)
    return lambda n: bytes([next(c) % 256]) * n


def test_env_has_every_secret_with_expected_format() -> None:
    env = parse_env(render_env(EnvOptions(domain="Argus.Truong.EDU.vn"), token=counter_token()))
    assert env["ARGUS_DOMAIN"] == "argus.truong.edu.vn"
    assert env["ARGUS_PUBLIC_URL"] == "https://argus.truong.edu.vn"
    assert env["ARGUS_EDGE_URL"] == "https://argus.truong.edu.vn:8443"
    assert env["ARGUS_S3_URL"] == "https://argus.truong.edu.vn:9443"
    assert env["ARGUS_RTSP_URL"] == "rtsp://argus.truong.edu.vn:8554"
    for k in (
        "POSTGRES_OWNER_PASSWORD",
        "POSTGRES_APP_PASSWORD",
        "VALKEY_PASSWORD",
        "NATS_CORE_PASSWORD",
    ):
        assert re.fullmatch(r"[0-9a-f]{48}", env[k]), k
    assert len(base64.b64decode(env["ARGUS_KEK_B64"])) == 32
    assert len(base64.b64decode(env["ARGUS_SIGNING_KEY_B64"])) == 32
    assert len(env["ARGUS_MEDIA_HOOK_SECRET"]) == 64
    secrets_ = [
        v for k, v in env.items() if "PASSWORD" in k or k.endswith(("_B64", "_SECRET", "_KEY"))
    ]
    assert len(set(secrets_)) == len(secrets_), "mỗi bí mật phải được sinh riêng"


def test_real_csprng_never_repeats() -> None:
    a, b = (parse_env(render_env(EnvOptions(domain="argus.local"))) for _ in range(2))
    for k in ("ARGUS_KEK_B64", "ARGUS_JWT_SECRET", "POSTGRES_OWNER_PASSWORD", "S3_SECRET_KEY"):
        assert a[k] != b[k]


def test_non_default_ports_appear_in_urls_and_ipv6_is_bracketed() -> None:
    env = parse_env(render_env(EnvOptions(domain="fd00::10", https_port=18443, s3_port=19443)))
    assert env["ARGUS_PUBLIC_URL"] == "https://[fd00::10]:18443"
    assert env["ARGUS_S3_URL"] == "https://[fd00::10]:19443"


def test_proxy_ip_is_outside_dynamic_range() -> None:
    o = EnvOptions(domain="argus.local", subnet="10.77.0.0/16")
    assert o.proxy_ip == "10.77.0.10"
    assert ipaddress.ip_address(o.proxy_ip) not in ipaddress.ip_network(o.dynamic_range)
    assert ipaddress.ip_network(o.dynamic_range).subnet_of(ipaddress.ip_network(o.subnet))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"domain": "https://argus.local"},
        {"domain": "argus.local:443"},
        {"domain": "argus local"},
        {"domain": "argus.local", "tls": "letsencrypt"},
        {"domain": "argus.local", "tls": "/etc/ssl/a.pem /etc/ssl/b.pem"},
        {"domain": "argus.local", "https_port": 8443},
        {"domain": "argus.local", "subnet": "172.31.250.0/30"},
        {"domain": "argus.local", "lan_hosts": ("192.168.1.10; rm -rf /",)},
        {"domain": "argus.local", "image_prefix": "ghcr.io/x/argus/"},
    ],
)
def test_invalid_options_are_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        render_env(EnvOptions(**kwargs))  # type: ignore[arg-type]


def test_tls_modes_and_quoting() -> None:
    env_text = render_env(
        EnvOptions(domain="argus.local", tls="/certs/fullchain.pem /certs/privkey.pem")
    )
    assert 'ARGUS_TLS="/certs/fullchain.pem /certs/privkey.pem"' in env_text
    assert parse_env(env_text)["ARGUS_TLS"] == "/certs/fullchain.pem /certs/privkey.pem"
    assert (
        parse_env(render_env(EnvOptions(domain="argus.local", tls="it@truong.edu.vn")))["ARGUS_TLS"]
        == "it@truong.edu.vn"
    )


def test_env_file_is_lf_only_and_never_overwritten(tmp_path: Path) -> None:
    from argus_api.cli import app
    from typer.testing import CliRunner

    out = tmp_path / ".env"
    r = CliRunner().invoke(app, ["setup", "env", "--domain", "argus.local", "--out", str(out)])
    assert r.exit_code == 0, r.output
    assert b"\r" not in out.read_bytes()
    first = out.read_bytes()
    r = CliRunner().invoke(app, ["setup", "env", "--domain", "argus.local", "--out", str(out)])
    assert r.exit_code != 0, "ghi đè .env = đổi KEK = mất dữ liệu ⇒ phải từ chối"
    assert out.read_bytes() == first


def test_face_model_pins_match_lock_file() -> None:
    lock = json.loads((ROOT / "scripts" / "models.lock.json").read_text("utf-8"))
    for name, (sha, urls) in setup_cmd.FACE_MODELS.items():
        assert lock[f"models/{name}"] == sha
        assert all(u.startswith("https://") for u in urls)


@pytest.fixture
def fake_models(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    blobs = {"a.onnx": b"model-a", "b.onnx": b"model-b"}
    monkeypatch.setattr(
        setup_cmd,
        "FACE_MODELS",
        {
            n: (hashlib.sha256(d).hexdigest(), (f"https://mirror1/{n}", f"https://mirror2/{n}"))
            for n, d in blobs.items()
        },
    )
    return blobs


def test_install_models_falls_back_to_second_mirror_and_is_idempotent(
    tmp_path: Path, fake_models: dict[str, bytes]
) -> None:
    calls: list[str] = []

    def fetch(url: str) -> bytes:
        calls.append(url)
        if "mirror1" in url:
            raise OSError("mất mạng")
        return fake_models[url.rsplit("/", 1)[1]]

    done = install_models(tmp_path, fetch=fetch)
    assert [n for n, _ in done] == ["a.onnx", "b.onnx"]
    assert (tmp_path / "a.onnx").read_bytes() == b"model-a"
    calls.clear()
    again = install_models(tmp_path, fetch=fetch)
    assert calls == [] and all("đã có" in how for _, how in again)


def test_install_models_rejects_tampered_file(
    tmp_path: Path, fake_models: dict[str, bytes]
) -> None:
    with pytest.raises(ValueError, match="SHA-256"):
        install_models(tmp_path / "out", fetch=lambda url: b"tampered")
    assert not (tmp_path / "out" / "a.onnx").exists(), (
        "tệp sai băm không được nằm lại trong thư mục mô hình"
    )


def test_install_models_from_offline_bundle(tmp_path: Path, fake_models: dict[str, bytes]) -> None:
    src = tmp_path / "bundle"
    src.mkdir()
    for n, d in fake_models.items():
        (src / n).write_bytes(d)

    def no_network(url: str) -> bytes:
        raise AssertionError("không được tải khi có gói offline")

    install_models(tmp_path / "models", source=src, fetch=no_network)
    assert (tmp_path / "models" / "b.onnx").read_bytes() == b"model-b"


# ── compose.yml + .env sinh ra ⇒ cấu hình prod hợp lệ ──
_VAR = re.compile(r"\$\{([A-Z0-9_]+)(?::?([-?])([^}]*))?\}")


def interpolate(value: str, env: dict[str, str]) -> str:
    """Nội suy kiểu compose cho ${VAR}, ${VAR:-mặc định}, ${VAR:?lỗi} (đủ cho compose.yml của ARGUS)."""

    def sub(m: re.Match[str]) -> str:
        name, op, arg = m.group(1), m.group(2), m.group(3) or ""
        if name in env and env[name] != "":
            return env[name]
        if op == "?":
            raise KeyError(f"thiếu biến bắt buộc {name}")
        return arg if op == "-" else ""

    return _VAR.sub(sub, value.replace("$$", "\0")).replace("\0", "$")


def test_compose_core_env_from_generated_env_is_valid_production_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env = parse_env(render_env(EnvOptions(domain="argus.truong.edu.vn", https_port=443)))
    spec = yaml.safe_load(COMPOSE.read_text("utf-8"))
    core_env = {
        k: interpolate(str(v), env) for k, v in spec["services"]["api"]["environment"].items()
    }
    assert spec["services"]["worker"]["environment"] == spec["services"]["api"]["environment"]
    assert spec["services"]["setup"]["environment"] == spec["services"]["api"]["environment"]
    for k in list(__import__("os").environ):
        if k.startswith("ARGUS_"):
            monkeypatch.delenv(k)
    for k, v in core_env.items():
        monkeypatch.setenv(k, v)
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.env == "prod"
    assert s.edge_mtls == "required"
    assert s.cookie_secure is True
    assert s.trusted_proxies == ["172.31.250.10/32"]
    assert s.cors_origins == ["https://argus.truong.edu.vn"]
    assert s.public_base_url == "https://argus.truong.edu.vn"
    assert s.media_whep_base == "https://argus.truong.edu.vn/media"
    assert s.s3_public_endpoint == "https://argus.truong.edu.vn:9443"
    assert set(s.mfa_required_roles) >= {"ORG_ADMIN", "AUDITOR"}
    assert len(s.kek()) == 32 and len(s.signing_seed()) == 32
    # Caddy có IP cố định đúng bằng proxy tin cậy duy nhất của Core
    caddy_ip = interpolate(spec["services"]["caddy"]["networks"]["frontend"]["ipv4_address"], env)
    assert f"{caddy_ip}/32" in s.trusted_proxies


def test_compose_hardening_invariants() -> None:
    spec = yaml.safe_load(COMPOSE.read_text("utf-8"))
    services = spec["services"]
    published = {n for n, s in services.items() if s.get("ports")}
    assert published == {"caddy", "mediamtx"}, "chỉ cổng vào và media được mở ra máy chủ"
    for name in ("postgres", "valkey", "nats", "s3"):
        nets = set(services[name]["networks"])
        assert nets <= {"backend", "storage"}, f"{name} không được nằm trên mạng có đường ra ngoài"
    assert spec["networks"]["backend"]["internal"] is True
    assert spec["networks"]["storage"]["internal"] is True
    for name, svc in services.items():
        assert "no-new-privileges:true" in svc.get("security_opt", []), name
        image = svc["image"]
        if not image.startswith("${"):  # image của ARGUS tự build; mọi image bên thứ ba ghim digest
            assert "@sha256:" in image, f"{name} chưa ghim digest"
    for name in ("api", "worker", "setup", "web", "caddy"):
        assert services[name].get("read_only") is True, name
        assert services[name].get("cap_drop") == ["ALL"], name
    assert services["caddy"].get("cap_add") == ["NET_BIND_SERVICE"]
