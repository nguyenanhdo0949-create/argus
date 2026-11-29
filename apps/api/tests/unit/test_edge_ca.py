"""CA nội bộ cho Edge: chứng chỉ cấp ra đúng chuẩn mTLS client, CSR xấu bị từ chối, khóa CA mã hóa bằng KEK."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import pytest
from argus_api.security.edge_ca import (
    CsrRejected,
    EdgeCA,
    fingerprint_sha256,
    normalize_fingerprint,
)
from cryptography import x509
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

KEK = b"k" * 32


def _csr(key: ec.EllipticCurvePrivateKey | rsa.RSAPrivateKey, cn: str = "toi-la-admin") -> str:
    csr = (
        x509.CertificateSigningRequestBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
        .add_extension(
            x509.BasicConstraints(ca=True, path_length=None), critical=True
        )  # yêu cầu làm CA ⇒ phải bị bỏ qua
        .sign(key, hashes.SHA256())
    )
    return csr.public_bytes(serialization.Encoding.PEM).decode()


def test_issue_client_cert_ignores_requested_subject_and_ca_flag(tmp_path: Path) -> None:
    ca = EdgeCA.create(tmp_path, KEK)
    edge_id, org_id = uuid.uuid4(), uuid.uuid4()
    issued = ca.issue(
        _csr(ec.generate_private_key(ec.SECP256R1())),
        edge_id=edge_id,
        org_id=org_id,
        org_code="DEMO",
        days=30,
    )
    cert = x509.load_pem_x509_certificate(issued.pem.encode())
    cert.verify_directly_issued_by(ca.certificate)  # chuỗi tới CA nội bộ
    assert cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == f"edge:{edge_id}"
    assert cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is False
    assert list(cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value) == [
        ExtendedKeyUsageOID.CLIENT_AUTH
    ]
    uris = cert.extensions.get_extension_for_class(
        x509.SubjectAlternativeName
    ).value.get_values_for_type(x509.UniformResourceIdentifier)
    assert uris == [f"urn:argus:edge:{org_id}:{edge_id}"]
    assert (
        issued.fingerprint
        == hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()
    )
    assert fingerprint_sha256(issued.pem) == issued.fingerprint
    assert normalize_fingerprint("AB:CD:ef") == "abcdef"
    assert 29 <= (issued.not_after - cert.not_valid_before_utc).days <= 30


def test_rejects_bad_csr_and_weak_key_types(tmp_path: Path) -> None:
    ca = EdgeCA.create(tmp_path, KEK)
    kw = {"edge_id": uuid.uuid4(), "org_id": uuid.uuid4(), "org_code": "DEMO"}
    with pytest.raises(CsrRejected, match="EC"):
        ca.issue(_csr(rsa.generate_private_key(public_exponent=65537, key_size=2048)), **kw)
    with pytest.raises(CsrRejected):
        ca.issue(
            "-----BEGIN CERTIFICATE REQUEST-----\nrac\n-----END CERTIFICATE REQUEST-----", **kw
        )
    good = x509.load_pem_x509_csr(_csr(ec.generate_private_key(ec.SECP256R1())).encode())
    der = bytearray(good.public_bytes(serialization.Encoding.DER))
    der[-5] ^= 0xFF  # hỏng chữ ký
    try:
        tampered = (
            x509.load_der_x509_csr(bytes(der)).public_bytes(serialization.Encoding.PEM).decode()
        )
    except ValueError:
        return  # thư viện từ chối ngay khi phân tích — cũng là kết quả chấp nhận được
    with pytest.raises(CsrRejected, match="Chữ ký"):
        ca.issue(tampered, **kw)


def test_ca_key_encrypted_with_kek_and_not_overwritten(tmp_path: Path) -> None:
    ca = EdgeCA.create(tmp_path, KEK)
    assert b"PRIVATE KEY" not in (tmp_path / "edge-ca.key.enc").read_bytes()
    assert EdgeCA.load(tmp_path, KEK).ca_pem == ca.ca_pem
    with pytest.raises(InvalidTag):
        EdgeCA.load(tmp_path, b"x" * 32)
    with pytest.raises(FileExistsError):
        EdgeCA.create(tmp_path, KEK)
    with pytest.raises(FileNotFoundError):
        EdgeCA.load_or_create(tmp_path / "khac", KEK, allow_create=False)
