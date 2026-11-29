"""Core thứ hai cho thử nghiệm mTLS ở dev: cổng 8010, ARGUS_EDGE_MTLS=required, tin proxy Caddy trong Docker.

Chạy cùng `infra/caddy/Caddyfile.edge` (Caddy ở https://localhost:8443 → host.docker.internal:8010).
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("ARGUS_EDGE_MTLS", "required")
# Docker Desktop đưa kết nối container → host.docker.internal tới Core qua loopback ⇒ proxy tin cậy = 127.0.0.1.
# Production: chỉ khai báo IP của Caddy, KHÔNG thêm dải mạng của Edge.
os.environ.setdefault("ARGUS_TRUSTED_PROXIES", '["127.0.0.1/32","::1/128"]')

from argus_api.cli import app  # noqa: E402 — phải đặt biến môi trường trước khi nạp cấu hình

sys.argv = ["argus", "serve", "--port", "8010"]
app()
