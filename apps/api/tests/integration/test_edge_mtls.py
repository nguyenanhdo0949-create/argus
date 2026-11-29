"""mTLS Edge↔Core (P6.2): CSR khi kích hoạt, đối chiếu dấu vân tay từ proxy tin cậy, gia hạn, thu hồi."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from tests.integration.conftest import login, ok


def _csr() -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    req = (
        x509.CertificateSigningRequestBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "edge")]))
        .sign(key, hashes.SHA256())
    )
    return req.public_bytes(serialization.Encoding.PEM).decode()


@pytest.fixture
def mtls(ctx: SimpleNamespace, tmp_path: Path) -> Iterator[SimpleNamespace]:
    s = ctx.c.settings
    saved = (s.edge_mtls, s.pki_dir, s.trusted_proxies, ctx.c._edge_ca)
    s.edge_mtls, s.pki_dir, s.trusted_proxies, ctx.c._edge_ca = (
        "required",
        tmp_path / "pki",
        ["127.0.0.1/32"],
        None,
    )
    try:
        yield s
    finally:
        s.edge_mtls, s.pki_dir, s.trusted_proxies, ctx.c._edge_ca = saved


async def _new_edge(client: httpx.AsyncClient, admin: dict[str, str], name: str) -> dict:
    site = ok(
        await client.post(
            "/api/v1/sites", headers=admin, json={"code": f"S{name[-3:]}", "name": "Cơ sở"}
        )
    )
    return ok(
        await client.post(
            "/api/v1/edge-nodes",
            headers=admin,
            json={"site_id": site["id"], "name": name, "room_ids": []},
        )
    )


async def test_mtls_activation_fingerprint_renewal_and_revocation(
    client: httpx.AsyncClient, org: SimpleNamespace, mtls: SimpleNamespace, ctx: SimpleNamespace
) -> None:
    admin = await login(client, org.code, "admin")
    edge = await _new_edge(client, admin, "edge-mtls")
    # Chế độ required: kích hoạt không có CSR bị từ chối (mã vẫn còn dùng được)
    r = await client.post(
        "/api/v1/edge/activate", json={"activation_code": edge["activation_code"]}
    )
    assert r.status_code == 422 and "CSR" in r.text
    act = ok(
        await client.post(
            "/api/v1/edge/activate",
            json={"activation_code": edge["activation_code"], "csr_pem": _csr()},
        )
    )
    cert = x509.load_pem_x509_certificate(act["client_cert_pem"].encode())
    ca = x509.load_pem_x509_certificate(act["ca_cert_pem"].encode())
    cert.verify_directly_issued_by(ca)
    fp = cert.fingerprint(hashes.SHA256()).hex()
    key = {"X-Edge-Key": act["api_key"]}

    # Không có chứng chỉ (header từ proxy) ⇒ từ chối dù khóa API đúng
    r = await client.get("/api/v1/edge/config", headers=key)
    assert r.status_code == 401 and "mTLS" in r.text
    # Proxy chuyển nguyên placeholder (máy khách không trình chứng chỉ) / giá trị rác ⇒ coi như thiếu chứng chỉ
    for junk in ("{http.request.tls.client.fingerprint}", "", "abc", "g" * 64):
        r = await client.get("/api/v1/edge/config", headers={**key, "x-client-cert-sha256": junk})
        assert r.status_code == 401 and "mTLS" in r.text, junk
    # Có dấu vân tay đúng (dạng có dấu ':' viết hoa như một số proxy) ⇒ chấp nhận
    colon = ":".join(fp[i : i + 2] for i in range(0, len(fp), 2)).upper()
    assert (
        await client.get("/api/v1/edge/config", headers={**key, "x-client-cert-sha256": colon})
    ).status_code == 200
    # Dấu vân tay của chứng chỉ khác ⇒ từ chối
    assert (
        await client.get("/api/v1/edge/config", headers={**key, "x-client-cert-sha256": "0" * 64})
    ).status_code == 401
    # Header gửi từ máy không phải proxy tin cậy ⇒ bị bỏ qua ⇒ từ chối
    mtls.trusted_proxies = ["10.0.0.0/8"]
    assert (
        await client.get("/api/v1/edge/config", headers={**key, "x-client-cert-sha256": fp})
    ).status_code == 401
    mtls.trusted_proxies = ["127.0.0.1/32"]

    # Production: proxy tin cậy chuyển tiếp, X-Forwarded-For mang IP Edge ở mạng khác ⇒ vẫn chấp nhận
    # (phép kiểm proxy xét KẾT NỐI TRỰC TIẾP, không xét IP Edge gốc)
    r = await client.get(
        "/api/v1/edge/config",
        headers={**key, "x-client-cert-sha256": fp, "x-forwarded-for": "10.20.30.40"},
    )
    assert r.status_code == 200
    # Máy trong mạng Edge gọi THẲNG Core (bỏ qua proxy) kèm header dấu vân tay đúng ⇒ header bị bỏ qua
    direct = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=ctx.app, client=("10.20.30.40", 5000)),
        base_url="http://test",
    )
    async with direct:
        r = await direct.get(
            "/api/v1/edge/config",
            headers={**key, "x-client-cert-sha256": fp, "x-forwarded-for": "127.0.0.1"},
        )
    assert r.status_code == 401 and "mTLS" in r.text

    # Gia hạn với khóa mới: chứng chỉ cũ mất hiệu lực ngay
    new = ok(
        await client.post(
            "/api/v1/edge/cert",
            headers={**key, "x-client-cert-sha256": fp},
            json={"csr_pem": _csr()},
        )
    )
    fp2 = (
        x509.load_pem_x509_certificate(new["client_cert_pem"].encode())
        .fingerprint(hashes.SHA256())
        .hex()
    )
    assert fp2 != fp
    assert (
        await client.get("/api/v1/edge/config", headers={**key, "x-client-cert-sha256": fp})
    ).status_code == 401
    assert (
        await client.get("/api/v1/edge/config", headers={**key, "x-client-cert-sha256": fp2})
    ).status_code == 200

    # Thu hồi trên Console ⇒ chứng chỉ hợp lệ cũng không dùng được nữa
    ok(await client.post(f"/api/v1/edge-nodes/{edge['id']}/revoke", headers=admin))
    assert (
        await client.get("/api/v1/edge/config", headers={**key, "x-client-cert-sha256": fp2})
    ).status_code == 401
    auditor = await login(client, org.code, "auditor")
    logs = ok(await client.get("/api/v1/audit?action=edge.cert_renewed", headers=auditor))
    assert len(logs) == 1 and logs[0]["data"]["new_serial"]
