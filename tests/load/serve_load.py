"""Core thứ hai CHỈ cho load test (cổng 8020): nới giới hạn kích hoạt Edge để dựng hàng chục Edge thử một lúc.

    py -3.12 -m uv run python tests/load/serve_load.py            # 1 worker
    $env:ARGUS_LOAD_WORKERS=4; py -3.12 -m uv run python tests/load/serve_load.py

Giới hạn 10 lần kích hoạt / 15 phút / IP của Core thật là biện pháp chống dò mã kích hoạt — không nới ở bản chạy thật.
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("ARGUS_EDGE_ACTIVATION_RATE_LIMIT", "1000")

from argus_api.cli import app

sys.argv = [
    "argus",
    "serve",
    "--port",
    "8020",
    "--workers",
    os.environ.get("ARGUS_LOAD_WORKERS", "1"),
]
app()
