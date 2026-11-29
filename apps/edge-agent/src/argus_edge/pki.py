"""Khóa và chứng chỉ client mTLS của Edge (P6.2).

- Khóa riêng EC P-256 sinh TẠI MÁY Edge, lưu `mtls.key` (quyền 600), không bao giờ gửi đi; Core chỉ nhận
  CSR và trả về chứng chỉ do CA nội bộ ký (`mtls.crt`) cùng chứng chỉ CA (`mtls-ca.crt`).
- Tên tệp KHÁC `edge.key` (khóa API của Edge, xem `EdgeSettings.key_file`) — không được ghi đè lẫn nhau.
- Gia hạn: còn < `renew_before_days` ngày ⇒ sinh khóa MỚI + CSR, gọi /edge/cert, thay tệp nguyên tử.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import os
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

KEY = "mtls.key"
CERT = "mtls.crt"
CA = "mtls-ca.crt"


def new_key_and_csr(common_name: str = "argus-edge") -> tuple[bytes, str]:
    """(khóa riêng PEM, CSR PEM). Chủ thể do Core tự đặt — CN ở đây chỉ để tiện đọc."""
    key = ec.generate_private_key(ec.SECP256R1())
    csr = (
        x509.CertificateSigningRequestBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)]))
        .sign(key, hashes.SHA256())
    )
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    return pem, csr.public_bytes(serialization.Encoding.PEM).decode()


def _write_private(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    with contextlib.suppress(OSError):  # Windows: dựa vào ACL thư mục dữ liệu
        path.chmod(0o600)


def save(data_dir: Path, key_pem: bytes, cert_pem: str, ca_pem: str) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    _write_private(data_dir / KEY, key_pem)
    (data_dir / CERT).write_text(cert_pem, "utf-8")
    (data_dir / CA).write_text(ca_pem, "utf-8")


def client_cert(data_dir: Path) -> tuple[str, str] | None:
    """(đường dẫn chứng chỉ, khóa) cho httpx — None nếu Edge chưa có chứng chỉ (Core chạy mTLS=off)."""
    cert, key = data_dir / CERT, data_dir / KEY
    return (str(cert), str(key)) if cert.exists() and key.exists() else None


def expires_in_days(data_dir: Path, now: dt.datetime | None = None) -> float | None:
    p = data_dir / CERT
    if not p.exists():
        return None
    cert = x509.load_pem_x509_certificate(p.read_bytes())
    now = now or dt.datetime.now(dt.UTC)
    return (cert.not_valid_after_utc - now).total_seconds() / 86400


def needs_renewal(data_dir: Path, renew_before_days: float = 30.0) -> bool:
    left = expires_in_days(data_dir)
    return left is not None and left < renew_before_days
