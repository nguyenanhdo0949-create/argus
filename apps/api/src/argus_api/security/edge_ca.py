"""CA nội bộ cấp chứng chỉ client cho Edge (mTLS Edge↔Core, P6.2).

- Edge tự sinh khóa riêng EC P-256 và gửi CSR khi kích hoạt/gia hạn — khóa riêng KHÔNG rời máy Edge.
- Core bỏ qua chủ thể/phần mở rộng trong CSR, tự đặt: CN=edge:<id>, O=<mã tổ chức>, SAN URI
  urn:argus:edge:<org>:<edge>, chỉ dùng xác thực client (EKU clientAuth), không phải CA.
- Khóa riêng của CA được mã hóa AES-256-GCM bằng khóa dẫn xuất HKDF từ KEK; chứng chỉ CA (công khai)
  được reverse proxy dùng để xác minh client ở tầng TLS.
- Thu hồi: Core so dấu vân tay chứng chỉ do proxy chuyển tới với bản ghi Edge và trạng thái ACTIVE ⇒ thu
  hồi Edge trên Console có hiệu lực ngay, không cần CRL/OCSP.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

CA_CERT = "edge-ca.crt"
CA_KEY = "edge-ca.key.enc"
ALLOWED_CURVES = (ec.SECP256R1, ec.SECP384R1)


class CsrRejected(ValueError):
    """CSR không hợp lệ (chữ ký sai, loại khóa không cho phép, định dạng hỏng)."""


@dataclass(frozen=True)
class IssuedCert:
    pem: str
    fingerprint: str  # SHA-256 của DER, hex chữ thường (giống {http.request.tls.client.fingerprint} của Caddy)
    serial: str
    not_after: dt.datetime


def fingerprint_sha256(cert: x509.Certificate | str | bytes) -> str:
    if not isinstance(cert, x509.Certificate):
        data = cert.encode() if isinstance(cert, str) else cert
        cert = x509.load_pem_x509_certificate(data)
    return hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()


def normalize_fingerprint(value: str) -> str:
    return value.strip().lower().replace(":", "")


class EdgeCA:
    def __init__(self, key: ec.EllipticCurvePrivateKey, cert: x509.Certificate) -> None:
        self._key, self._cert = key, cert

    # ── Lưu trữ ──
    @staticmethod
    def _wrap_key(kek: bytes) -> bytes:
        return HKDF(
            algorithm=hashes.SHA256(), length=32, salt=None, info=b"argus-edge-ca-v1"
        ).derive(kek)

    @classmethod
    def create(cls, pki_dir: Path, kek: bytes, *, common_name: str = "ARGUS Edge CA") -> EdgeCA:
        if (pki_dir / CA_KEY).exists():
            raise FileExistsError(f"CA đã tồn tại tại {pki_dir} — không ghi đè")
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name(
            [
                x509.NameAttribute(NameOID.COMMON_NAME, common_name),
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, "ARGUS"),
            ]
        )
        now = dt.datetime.now(dt.UTC)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=False,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=True,
                    crl_sign=True,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False
            )
            .sign(key, hashes.SHA256())
        )
        pki_dir.mkdir(parents=True, exist_ok=True)
        der = key.private_bytes(
            serialization.Encoding.DER,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        nonce = os.urandom(12)
        (pki_dir / CA_KEY).write_bytes(
            nonce + AESGCM(cls._wrap_key(kek)).encrypt(nonce, der, b"argus-edge-ca")
        )
        (pki_dir / CA_CERT).write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        with contextlib.suppress(OSError):  # Windows: dựa vào ACL thư mục
            (pki_dir / CA_KEY).chmod(0o600)
        return cls(key, cert)

    @classmethod
    def load(cls, pki_dir: Path, kek: bytes) -> EdgeCA:
        blob = (pki_dir / CA_KEY).read_bytes()
        der = AESGCM(cls._wrap_key(kek)).decrypt(blob[:12], blob[12:], b"argus-edge-ca")
        key = serialization.load_der_private_key(der, password=None)
        if not isinstance(key, ec.EllipticCurvePrivateKey):
            raise ValueError("Khóa CA không phải EC")
        cert = x509.load_pem_x509_certificate((pki_dir / CA_CERT).read_bytes())
        return cls(key, cert)

    @classmethod
    def load_or_create(cls, pki_dir: Path, kek: bytes, *, allow_create: bool) -> EdgeCA:
        if (pki_dir / CA_KEY).exists():
            return cls.load(pki_dir, kek)
        if not allow_create:
            raise FileNotFoundError(
                f"Chưa khởi tạo CA cho Edge tại {pki_dir} — chạy: argus keys edge-ca-init"
            )
        return cls.create(pki_dir, kek)

    @property
    def ca_pem(self) -> str:
        return self._cert.public_bytes(serialization.Encoding.PEM).decode()

    @property
    def certificate(self) -> x509.Certificate:
        return self._cert

    # ── Cấp chứng chỉ ──
    def issue(
        self, csr_pem: str, *, edge_id: uuid.UUID, org_id: uuid.UUID, org_code: str, days: int = 365
    ) -> IssuedCert:
        try:
            csr = x509.load_pem_x509_csr(csr_pem.encode())
        except ValueError as exc:
            raise CsrRejected("CSR không đọc được (cần PEM)") from exc
        if not csr.is_signature_valid:
            raise CsrRejected("Chữ ký CSR không hợp lệ")
        pub = csr.public_key()
        if not isinstance(pub, ec.EllipticCurvePublicKey) or not isinstance(
            pub.curve, ALLOWED_CURVES
        ):
            raise CsrRejected("Chỉ chấp nhận khóa EC P-256/P-384")
        now = dt.datetime.now(dt.UTC)
        subject = x509.Name(
            [
                x509.NameAttribute(NameOID.COMMON_NAME, f"edge:{edge_id}"),
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, org_code[:64]),
                x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, "ARGUS Edge"),
            ]
        )
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(self._cert.subject)
            .public_key(pub)
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(days=days))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=False,
                    crl_sign=False,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
            .add_extension(
                x509.SubjectAlternativeName(
                    [x509.UniformResourceIdentifier(f"urn:argus:edge:{org_id}:{edge_id}")]
                ),
                critical=False,
            )
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(self._key.public_key()),
                critical=False,
            )
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(pub), critical=False)
            .sign(self._key, hashes.SHA256())
        )
        return IssuedCert(
            cert.public_bytes(serialization.Encoding.PEM).decode(),
            fingerprint_sha256(cert),
            format(cert.serial_number, "x"),
            cert.not_valid_after_utc,
        )
