"""Dòng lệnh tác tử kiểm tra máy thi.

argus-exam-agent check                       # tự kiểm tra trước giờ thi (không gửi gì)
argus-exam-agent run --core https://core.example.edu.vn
    Token phiên thi: biến môi trường ARGUS_EXAM_TOKEN, hoặc dán đường dẫn vào thi khi được hỏi
    (không nhận token qua tham số dòng lệnh — tham số hiện trong danh sách tiến trình).
"""

from __future__ import annotations

import argparse
import getpass
import logging
import os
import re
import signal
import sys
import threading
from pathlib import Path

from argus_exam_agent.agent import IntegrityAgent, PrintSender, TelemetrySender
from argus_exam_agent.probes import SystemProbe
from argus_exam_agent.rules import load_rules

TOKEN_RE = re.compile(r"(?:^|[#&?])t=([A-Za-z0-9._-]+)")


def token_from(text: str) -> str | None:
    text = text.strip()
    m = TOKEN_RE.search(text)
    if m:
        return m.group(1)
    return text if re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", text) else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="argus-exam-agent", description="Tác tử kiểm tra máy thi ARGUS (prototype)"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    chk = sub.add_parser("check", help="Tự kiểm tra máy trước giờ thi (không gửi dữ liệu)")
    chk.add_argument("--rules", type=Path)
    run = sub.add_parser("run", help="Giám sát trong giờ thi và gửi telemetry về Core")
    run.add_argument("--core", required=True, help="Địa chỉ Core, vd https://core.truong.edu.vn")
    run.add_argument("--interval", type=float, default=5.0)
    run.add_argument("--rules", type=Path)
    run.add_argument("--dry-run", action="store_true", help="In sự kiện thay vì gửi")
    run.add_argument(
        "--insecure", action="store_true", help="Bỏ kiểm tra TLS (CHỈ dùng khi thử nghiệm nội bộ)"
    )
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # không in từng yêu cầu HTTP
    rules = load_rules(args.rules)

    if args.cmd == "check":
        probe = SystemProbe()
        snap = probe.snapshot()
        found = {cat: sorted(snap.processes & names) for cat, (_, names) in rules.items()}
        vm = probe.vm_marker()
        print("Kiểm tra máy thi:")
        print(f"  Máy ảo: {'CÓ — ' + vm if vm else 'không phát hiện'}")
        print(
            f"  Phiên điều khiển từ xa: {'CÓ' if snap.remote_session else 'không' if snap.remote_session is not None else 'không kiểm tra được'}"
        )
        print(
            f"  Số màn hình: {snap.monitors if snap.monitors is not None else 'không kiểm tra được'}"
        )
        for cat, names in found.items():
            print(f"  {cat}: {', '.join(names) if names else 'không có'}")
        problems = (
            bool(vm) or bool(snap.remote_session) or (snap.monitors or 1) > 1 or any(found.values())
        )
        print("⇒ " + ("Cần xử lý các mục trên trước khi vào thi." if problems else "Máy sẵn sàng."))
        return 1 if problems else 0

    token = os.environ.get("ARGUS_EXAM_TOKEN") or token_from(
        getpass.getpass("Dán đường dẫn vào thi (do giám thị cấp): ")
    )
    if not token:
        print("Không đọc được token phiên thi.", file=sys.stderr)
        return 2
    sender = (
        PrintSender()
        if args.dry_run
        else TelemetrySender(args.core, token, verify=not args.insecure)
    )
    agent = IntegrityAgent(sender, rules=rules)
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    print("Tác tử đang chạy — đóng cửa sổ này sau khi đã nộp bài.")
    try:
        agent.run(stop, args.interval)
    except PermissionError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
