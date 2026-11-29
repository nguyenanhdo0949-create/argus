"""PKI phía Edge: khóa sinh tại chỗ, CSR hợp lệ, lưu chứng chỉ, tự gia hạn khi sắp hết hạn."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from types import SimpleNamespace

from argus_edge import pki
from argus_edge.agent import EdgeAgent
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


def _ca() -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "CA thử")])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now)
        .not_valid_after(now + dt.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256())
    )
    return key, cert


def _sign(
    csr_pem: str, ca: tuple[ec.EllipticCurvePrivateKey, x509.Certificate], days: float
) -> str:
    csr = x509.load_pem_x509_csr(csr_pem.encode())
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(csr.subject)
        .issuer_name(ca[1].subject)
        .public_key(csr.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + dt.timedelta(days=days))
        .sign(ca[0], hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.PEM).decode()


def test_key_csr_and_storage(tmp_path: Path) -> None:
    key_pem, csr_pem = pki.new_key_and_csr("edge-phong-a101")
    csr = x509.load_pem_x509_csr(csr_pem.encode())
    assert csr.is_signature_valid and isinstance(csr.public_key().curve, ec.SECP256R1)  # type: ignore[union-attr]
    assert (
        b"PRIVATE KEY" in key_pem and b"PRIVATE KEY" not in csr_pem.encode()
    )  # khóa riêng không nằm trong CSR
    assert pki.client_cert(tmp_path) is None and pki.expires_in_days(tmp_path) is None
    ca = _ca()
    pki.save(
        tmp_path,
        key_pem,
        _sign(csr_pem, ca, 365),
        ca[1].public_bytes(serialization.Encoding.PEM).decode(),
    )
    cert, key = pki.client_cert(tmp_path)  # type: ignore[misc]
    assert Path(cert).exists() and Path(key).read_bytes() == key_pem
    assert 364 < pki.expires_in_days(tmp_path) <= 365  # type: ignore[operator]
    assert not pki.needs_renewal(tmp_path, 30)


def test_agent_renews_certificate_before_expiry(tmp_path: Path) -> None:
    ca = _ca()
    key_pem, csr_pem = pki.new_key_and_csr()
    ca_pem = ca[1].public_bytes(serialization.Encoding.PEM).decode()
    pki.save(tmp_path, key_pem, _sign(csr_pem, ca, 10), ca_pem)  # còn 10 ngày < 30
    used: list = []

    class FakeClient:
        def renew_cert(self, csr: str) -> dict:
            return {
                "client_cert_pem": _sign(csr, ca, 365),
                "ca_cert_pem": ca_pem,
                "cert_not_after": "2027-11-23",
            }

        def use_cert(self, cert: tuple[str, str] | None) -> None:
            used.append(cert)

    agent = SimpleNamespace(
        settings=SimpleNamespace(data_dir=tmp_path, cert_renew_before_days=30.0),
        client=FakeClient(),
    )
    assert EdgeAgent.renew_cert_if_due(agent) is True  # type: ignore[arg-type]
    assert pki.expires_in_days(tmp_path) > 300  # type: ignore[operator]
    assert (tmp_path / pki.KEY).read_bytes() != key_pem  # đổi cả khóa riêng, không chỉ chứng chỉ
    assert used == [pki.client_cert(tmp_path)]
    assert EdgeAgent.renew_cert_if_due(agent) is False  # còn hạn dài ⇒ không gia hạn lại


def test_mtls_files_do_not_clobber_api_key(tmp_path: Path, monkeypatch) -> None:
    """Hồi quy: khóa riêng mTLS từng trùng tên `edge.key` với khóa API ⇒ kích hoạt xong mất khóa API."""
    from argus_edge.settings import EdgeSettings

    monkeypatch.delenv("ARGUS_EDGE_API_KEY", raising=False)
    s = EdgeSettings(data_dir=tmp_path)
    assert s.key_file.name not in {pki.KEY, pki.CERT, pki.CA}
    s.save_key("edk_thu_nghiem")  # giống thứ tự trong `argus-edge activate`
    ca = _ca()
    key_pem, csr_pem = pki.new_key_and_csr()
    pki.save(
        tmp_path,
        key_pem,
        _sign(csr_pem, ca, 365),
        ca[1].public_bytes(serialization.Encoding.PEM).decode(),
    )
    assert s.load_key() == "edk_thu_nghiem"
    assert (tmp_path / pki.KEY).read_bytes() == key_pem
