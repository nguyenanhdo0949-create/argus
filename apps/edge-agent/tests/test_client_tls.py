"""mTLS thật ở tầng TLS: Edge phải trình chứng chỉ client khi `verify` là đường dẫn CA riêng.

Hồi quy: httpx 0.28 bỏ qua `cert=` khi `verify=<str>` ⇒ Edge kết nối KHÔNG kèm chứng chỉ (transport giả
trong các test khác không phát hiện được). Ở đây dựng máy chủ HTTPS cục bộ đòi chứng chỉ client.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import ipaddress
import json
import ssl
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from argus_edge import pki
from argus_edge.client import CoreClient, CoreUnavailable
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

PEM = serialization.Encoding.PEM


def _ca(cn: str) -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(False, False, False, False, False, True, True, False, False),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )
    return key, cert


def _leaf(
    ca: tuple[ec.EllipticCurvePrivateKey, x509.Certificate],
    public_key: ec.EllipticCurvePublicKey,
    cn: str,
    *,
    server: bool,
) -> x509.Certificate:
    now = dt.datetime.now(dt.UTC)
    b = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
        .issuer_name(ca[1].subject)
        .public_key(public_key)
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage(
                [ExtendedKeyUsageOID.SERVER_AUTH if server else ExtendedKeyUsageOID.CLIENT_AUTH]
            ),
            critical=False,
        )
    )
    if server:
        b = b.add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
    return b.sign(ca[0], hashes.SHA256())


class _Whoami(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        der = self.connection.getpeercert(binary_form=True)  # type: ignore[attr-defined]
        body = json.dumps({"name": hashlib.sha256(der).hexdigest() if der else None}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def pki_env(tmp_path: Path) -> Iterator[dict]:
    server_ca, edge_ca = _ca("CA máy chủ thử"), _ca("CA Edge thử")
    skey = ec.generate_private_key(ec.SECP256R1())
    (tmp_path / "server.crt").write_bytes(
        _leaf(server_ca, skey.public_key(), "localhost", server=True).public_bytes(PEM)
    )
    (tmp_path / "server.key").write_bytes(
        skey.private_bytes(PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    (tmp_path / "server-ca.crt").write_bytes(server_ca[1].public_bytes(PEM))

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp_path / "server.crt", tmp_path / "server.key")
    ctx.verify_mode = ssl.CERT_OPTIONAL  # như Caddy `verify_if_given`
    ctx.load_verify_locations(cadata=edge_ca[1].public_bytes(PEM).decode())
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Whoami)
    httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        yield {
            "url": f"https://127.0.0.1:{httpd.server_address[1]}",
            "server_ca": str(tmp_path / "server-ca.crt"),
            "edge_ca": edge_ca,
            "dir": tmp_path,
        }
    finally:
        httpd.shutdown()
        httpd.server_close()


def _issue(
    env: dict, ca: tuple[ec.EllipticCurvePrivateKey, x509.Certificate], sub: str
) -> tuple[str, str]:
    key_pem, csr_pem = pki.new_key_and_csr()
    csr = x509.load_pem_x509_csr(csr_pem.encode())
    cert = _leaf(ca, csr.public_key(), "edge:thu", server=False)  # type: ignore[arg-type]
    d = env["dir"] / sub
    pki.save(d, key_pem, cert.public_bytes(PEM).decode(), ca[1].public_bytes(PEM).decode())
    return pki.client_cert(d)  # type: ignore[return-value]


def test_client_presents_certificate_with_private_server_ca(pki_env: dict) -> None:
    cert = _issue(pki_env, pki_env["edge_ca"], "edge")
    fp = hashlib.sha256(
        x509.load_pem_x509_certificate(Path(cert[0]).read_bytes()).public_bytes(
            serialization.Encoding.DER
        )
    ).hexdigest()
    c = CoreClient(pki_env["url"], "edge_thu", verify=pki_env["server_ca"], cert=cert)
    assert c.whoami()["name"] == fp  # máy chủ thấy đúng chứng chỉ client

    # Không có chứng chỉ ⇒ kết nối vẫn được (verify_if_given) nhưng máy chủ không thấy chứng chỉ nào
    assert (
        CoreClient(pki_env["url"], "edge_thu", verify=pki_env["server_ca"]).whoami()["name"] is None
    )

    # Nạp chứng chỉ sau khi gia hạn: ngữ cảnh TLS mới mang chứng chỉ mới
    c2 = CoreClient(pki_env["url"], "edge_thu", verify=pki_env["server_ca"])
    c2.use_cert(cert)
    assert c2.whoami()["name"] == fp


def test_foreign_ca_certificate_is_rejected_at_tls(pki_env: dict) -> None:
    foreign = _issue(pki_env, _ca("CA lạ"), "foreign")
    with pytest.raises(CoreUnavailable):
        CoreClient(pki_env["url"], "edge_thu", verify=pki_env["server_ca"], cert=foreign).whoami()


def test_server_certificate_is_verified(pki_env: dict) -> None:
    """CA máy chủ sai ⇒ từ chối (không âm thầm tắt kiểm tra chứng chỉ máy chủ)."""
    other = pki_env["dir"] / "other-ca.crt"
    other.write_bytes(_ca("CA khác")[1].public_bytes(PEM))
    with pytest.raises(CoreUnavailable):
        CoreClient(pki_env["url"], "edge_thu", verify=str(other)).whoami()
