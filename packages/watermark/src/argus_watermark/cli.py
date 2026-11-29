"""Dòng lệnh watermark đề thi.

    argus-watermark embed trang.png --out ra/ --registry so-ban-in.jsonl --exam PY --session CA1 \
        --candidates ds.csv            # mỗi dòng: ma_thi_sinh,ghe,ma_de → một ảnh/bản cho từng thí sinh
    argus-watermark trace anh-lo.jpg --registry so-ban-in.jsonl
Khóa bí mật: biến môi trường ARGUS_WM_KEY (hex/chuỗi) — không đặt trong tham số dòng lệnh.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from argus_watermark.core import embed, trace
from argus_watermark.registry import Registry


def _key() -> bytes:
    k = os.environ.get("ARGUS_WM_KEY", "")
    if len(k) < 16:
        raise SystemExit("Đặt khóa bí mật ARGUS_WM_KEY (≥ 16 ký tự) trước khi dùng")
    return k.encode()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="argus-watermark")
    sub = ap.add_subparsers(dest="cmd", required=True)
    em = sub.add_parser("embed")
    em.add_argument("page", type=Path)
    em.add_argument("--out", type=Path, required=True)
    em.add_argument("--registry", type=Path, required=True)
    em.add_argument("--exam", required=True)
    em.add_argument("--session", required=True)
    em.add_argument("--candidates", type=Path, required=True, help="CSV: ma_thi_sinh,ghe,ma_de")
    em.add_argument("--strength", type=float, default=3.0)
    tr = sub.add_parser("trace")
    tr.add_argument("image", type=Path)
    tr.add_argument("--registry", type=Path, required=True)
    args = ap.parse_args(argv)
    key = _key()
    reg = Registry(args.registry)

    if args.cmd == "embed":
        page = np.asarray(Image.open(args.page).convert("RGB"))
        args.out.mkdir(parents=True, exist_ok=True)
        rows = [
            r
            for r in csv.reader(args.candidates.read_text("utf-8-sig").splitlines())
            if r and r[0].strip()
        ]
        for code, seat, variant in (
            (
                r[0].strip(),
                (r[1].strip() if len(r) > 1 else None),
                (r[2].strip() if len(r) > 2 else None),
            )
            for r in rows
        ):
            rec = reg.issue(
                exam=args.exam,
                session=args.session,
                variant=variant,
                candidate_code=code,
                seat=seat,
                page_size=(page.shape[1], page.shape[0]),
            )
            Image.fromarray(embed(page, rec.copy_id, key, strength=args.strength)).save(
                args.out / f"{args.session}_{code}.png"
            )
        print(f"✓ Đã tạo {len(rows)} bản, sổ đăng ký: {args.registry} ({len(reg)} bản)")
        return 0

    img = np.asarray(Image.open(args.image).convert("RGB"))
    res, how = trace(img, key, sizes=reg.page_sizes())
    if res.copy_id is not None:
        found = reg.lookup(res.copy_id)
        print(
            json.dumps(
                {
                    "copy_id": res.copy_id,
                    "confidence": res.confidence,
                    "method": how,
                    "record": found.__dict__ if found else None,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if rec else 4
    print(
        "Không tìm thấy watermark hợp lệ (ảnh quá biến dạng, khác khóa, hoặc không phải bản do hệ thống phát hành).",
        file=sys.stderr,
    )
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
