"""Diễn tập sao lưu / khôi phục (P6.4) — chạy được trong lúc hệ thống đang phục vụ (pg_dump lấy ảnh chụp nhất quán).

    py -3.12 -m uv run python scripts/backup_restore_drill.py [--keep-db]

1. Sao lưu: `pg_dump -Fc` CSDL (trong container PostgreSQL dev) + tải toàn bộ kho đối tượng bằng chứng (S3).
2. Khôi phục vào CSDL MỚI `argus_drill_<thời điểm>` (không đụng CSDL đang chạy).
3. Kiểm chứng trên bản khôi phục:
   - chuỗi băm nhật ký kiểm toán của MỌI tổ chức (liên tục, không bị sửa);
   - mọi niêm phong ca thi: tính lại gốc Merkle từ bằng chứng + kiểm chữ ký Ed25519;
   - mọi bằng chứng VERIFIED có trong bản sao kho đối tượng và đúng SHA-256;
   - số dòng các bảng "lạnh" khớp CSDL nguồn.
4. Xóa CSDL diễn tập (trừ khi --keep-db); giữ tệp sao lưu trong var/backup/ (không commit). Ghi báo cáo JSON.
Production: chạy cùng cách trên máy chủ CSDL thật, đích sao lưu nằm NGOÀI máy chủ (xem docs/ops/backup-restore.md).
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
from argus_api.audit.chain import AuditLog
from argus_api.db.models import Evidence, Organization, Seal
from argus_api.domain.merkle import merkle_root
from argus_api.modules.evidence import _leaves, seal_message
from argus_api.security.signing import verify_signature
from argus_api.settings import get_settings
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

ROOT = Path(__file__).resolve().parents[1]
PG = "argus-dev-postgres-1"
COLD_TABLES = [
    "organization",
    "app_user",
    "role_grant",
    "site",
    "room",
    "seat",
    "candidate",
    "exam",
    "exam_session",
    "seal",
    "audit_daily_root",
]


def pg(cmd: str) -> str:
    """Lệnh trong container PostgreSQL với tài khoản quản trị của container (không in mật khẩu)."""
    full = ["docker", "exec", PG, "sh", "-c", cmd.replace("PSQL", 'psql -U "$POSTGRES_USER" -At')]
    return subprocess.run(full, capture_output=True, text=True, check=True).stdout.strip()  # noqa: S603


def counts(db: str) -> dict[str, int]:
    out = {}
    for t in COLD_TABLES:
        out[t] = int(pg(f'PSQL -d {db} -c "SELECT count(*) FROM {t}"'))  # noqa: S608 — tên bảng từ hằng COLD_TABLES
    return out


async def verify_restored(url: str, s3_dir: Path) -> dict[str, Any]:
    engine = create_async_engine(url)
    res: dict[str, Any] = {
        "audit": {},
        "seals": {"ok": 0, "bad": []},
        "evidence": {"ok": 0, "missing": 0, "mismatch": 0},
    }
    try:
        async with AsyncSession(engine) as s:
            for org in (await s.scalars(select(Organization))).all():
                v = await AuditLog().verify(s, org.id)
                res["audit"][org.code] = {
                    "ok": v.ok,
                    "records": v.count,
                    **({} if v.ok else {"error": v.reason}),
                }
            for seal in (await s.scalars(select(Seal))).all():
                _, leaves = await _leaves(s, seal.session_id)
                root = merkle_root(leaves)
                sig_ok = verify_signature(
                    base64.b64decode(seal.manifest["public_key_b64"]),
                    base64.b64decode(seal.signature),
                    seal_message(root, len(leaves), seal.session_id, seal.signed_at),
                )
                if root.hex() == seal.merkle_root and sig_ok:
                    res["seals"]["ok"] += 1
                else:
                    res["seals"]["bad"].append(str(seal.session_id))
            for e in (await s.scalars(select(Evidence).where(Evidence.status == "VERIFIED"))).all():
                f = s3_dir / e.storage_key
                if not f.exists():
                    res["evidence"]["missing"] += 1
                elif hashlib.sha256(f.read_bytes()).hexdigest() != e.sha256:
                    res["evidence"]["mismatch"] += 1
                else:
                    res["evidence"]["ok"] += 1
            res["evidence"]["rows_total"] = int(
                await s.scalar(select(func.count()).select_from(Evidence)) or 0
            )
            await s.execute(text("SELECT 1"))
    finally:
        await engine.dispose()
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep-db", action="store_true")
    a = ap.parse_args()
    st = get_settings()
    src_db = st.database_url.rsplit("/", 1)[1]
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    out = ROOT / "var" / "backup" / stamp
    out.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"stamp": stamp, "source_db": src_db}

    # 1) Sao lưu CSDL (trực tuyến) + số dòng bảng lạnh của nguồn ngay trước khi chụp
    report["source_counts"] = counts(src_db)
    t = time.perf_counter()
    pg(f'pg_dump -U "$POSTGRES_USER" -d {src_db} -Fc -Z 6 -f /tmp/argus-{stamp}.dump')
    subprocess.run(  # noqa: S603
        ["docker", "cp", f"{PG}:/tmp/argus-{stamp}.dump", str(out / "argus.dump")],  # noqa: S607
        check=True,
        capture_output=True,
    )
    report["dump"] = {
        "seconds": round(time.perf_counter() - t, 1),
        "mb": round((out / "argus.dump").stat().st_size / 2**20, 1),
    }
    print(f"✓ pg_dump {report['dump']['mb']} MB trong {report['dump']['seconds']} s")

    # 2) Sao lưu kho đối tượng bằng chứng
    t = time.perf_counter()
    s3 = boto3.client(
        "s3",
        endpoint_url=st.s3_endpoint,
        aws_access_key_id=st.s3_access_key.get_secret_value(),
        aws_secret_access_key=st.s3_secret_key.get_secret_value(),
        region_name=st.s3_region,
    )
    n = size = 0
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=st.s3_bucket):
        for obj in page.get("Contents", []):
            dst = out / "s3" / obj["Key"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            s3.download_file(st.s3_bucket, obj["Key"], str(dst))
            n, size = n + 1, size + obj["Size"]
    report["s3"] = {
        "objects": n,
        "mb": round(size / 2**20, 1),
        "seconds": round(time.perf_counter() - t, 1),
    }
    print(f"✓ kho đối tượng: {n} tệp, {report['s3']['mb']} MB trong {report['s3']['seconds']} s")

    # 3) Khôi phục vào CSDL mới
    drill = f"argus_drill_{stamp.replace('-', '_')}"
    t = time.perf_counter()
    pg(f'createdb -U "$POSTGRES_USER" {drill}')
    pg(f'pg_restore -U "$POSTGRES_USER" -d {drill} --exit-on-error /tmp/argus-{stamp}.dump')
    report["restore"] = {"database": drill, "seconds": round(time.perf_counter() - t, 1)}
    print(f"✓ khôi phục vào {drill} trong {report['restore']['seconds']} s")

    # 4) Kiểm chứng
    t = time.perf_counter()
    report["restored_counts"] = counts(drill)
    url = st.database_url.rsplit("/", 1)[0] + "/" + drill
    report["verify"] = asyncio.run(verify_restored(url, out / "s3"))
    report["verify"]["seconds"] = round(time.perf_counter() - t, 1)
    v = report["verify"]
    ok = (
        all(x["ok"] for x in v["audit"].values())
        and not v["seals"]["bad"]
        and v["evidence"]["missing"] == 0
        and v["evidence"]["mismatch"] == 0
        and report["restored_counts"] == report["source_counts"]
    )
    report["ok"] = ok
    if not a.keep_db:
        pg(f'dropdb -U "$POSTGRES_USER" {drill}')
    pg(f"rm -f /tmp/argus-{stamp}.dump")
    (out / "drill.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n"
    )
    audit_total = sum(x["records"] for x in v["audit"].values())
    print(
        f"{'ĐẠT' if ok else 'KHÔNG ĐẠT'}: kiểm toán {audit_total} bản ghi/{len(v['audit'])} tổ chức · niêm phong {v['seals']['ok']} đúng, {len(v['seals']['bad'])} sai"
        f" · bằng chứng {v['evidence']['ok']} khớp, {v['evidence']['missing']} thiếu, {v['evidence']['mismatch']} sai băm"
        f" · bảng lạnh {'khớp' if report['restored_counts'] == report['source_counts'] else 'LỆCH'} → {(out / 'drill.json').relative_to(ROOT)}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
