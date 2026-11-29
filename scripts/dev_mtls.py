"""Chuẩn bị mTLS cho môi trường dev: CA Edge (Core) + chứng chỉ máy chủ cho cổng Edge của Caddy.

    py -3.12 -m uv run python scripts/dev_mtls.py

Tạo (nếu chưa có) trong `var/pki/`:
  edge-ca.crt, edge-ca.key.enc   — CA nội bộ cấp chứng chỉ client cho Edge (khóa mã hóa bằng KEK dev)
  server/ca.crt, server/server.{crt,key} — CA dev + chứng chỉ máy chủ cho localhost (Caddy dùng)
CHỈ DÀNH CHO DEV: production dùng chứng chỉ máy chủ thật (ACME/CA doanh nghiệp) và `argus keys edge-ca-init`.
"""

from __future__ import annotations

import datetime as dt
import ipaddress
from pathlib import Path

from argus_api.security.edge_ca import EdgeCA
from argus_api.settings import get_settings
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def server_certs(out: Path) -> None:
    if (out / "server.crt").exists():
        return
    out.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.UTC)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ARGUS Dev Server CA")])
    ca = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + dt.timedelta(days=825))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(ca_key, hashes.SHA256())
    )
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")]))
        .issuer_name(ca_name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + dt.timedelta(days=397))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    (out / "ca.crt").write_bytes(ca.public_bytes(pem))
    (out / "server.crt").write_bytes(leaf.public_bytes(pem))
    (out / "server.key").write_bytes(
        key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )


def main() -> None:
    s = get_settings()
    EdgeCA.load_or_create(s.pki_dir, s.kek(), allow_create=s.env != "prod")
    server_certs(s.pki_dir / "server")
    print(f"✓ PKI dev tại {s.pki_dir.resolve()}")


if __name__ == "__main__":
    main()
