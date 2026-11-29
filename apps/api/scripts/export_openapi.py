"""Xuất đặc tả OpenAPI của Core ra apps/web/lib/api/openapi.json (nguồn sinh kiểu TypeScript cho Console).

uv run python apps/api/scripts/export_openapi.py && (cd apps/web && pnpm gen:api)
"""

from __future__ import annotations

import json
from pathlib import Path

from argus_api.main import create_app

OUT = Path(__file__).resolve().parents[3] / "apps" / "web" / "lib" / "api" / "openapi.json"

if __name__ == "__main__":
    spec = create_app().openapi()
    OUT.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    print(f"Đã ghi {OUT} ({len(spec['paths'])} đường dẫn)")
