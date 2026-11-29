"""Danh mục tiến trình cần chú ý trong giờ thi trên máy (tên ảnh thực thi, chữ thường, bỏ ".exe").

Chỉ liệt kê tiến trình GIAO DIỆN/PHIÊN đang hoạt động, không liệt kê dịch vụ nền cài sẵn (vd
TeamViewer_Service chạy thường trực khi đã cài) để tránh báo sai cho máy phòng lab có cài công cụ hỗ trợ.
Danh mục là cấu hình của hội đồng thi — có thể ghi đè bằng tệp JSON (`--rules`).
"""

from __future__ import annotations

import json
from pathlib import Path

#: loại → (kind gửi về Core, tập tên tiến trình)
DEFAULT_RULES: dict[str, tuple[str, frozenset[str]]] = {
    "remote_control": (
        "remote_desktop",
        frozenset(
            {
                "teamviewer",  # TeamViewer.exe (giao diện/phiên), không phải TeamViewer_Service
                "ultraviewer_desktop",  # UltraViewer — rất phổ biến ở Việt Nam
                "rustdesk",
                "remoting_host",  # Chrome Remote Desktop host
                "mstsc",  # Remote Desktop Connection (điều khiển máy khác)
                "vncviewer",
                "winvnc",
                "tvnserver",
                "parsecd",
            }
        ),
    ),
    "screen_capture": (
        "screen_capture",
        frozenset(
            {
                "obs64",
                "obs32",
                "obs",
                "bdcam",  # Bandicam
                "sharex",
                "camtasiastudio",
                "camrecorder",
                "screenrec",
                "snippingtool",
                "screenclippinghost",  # Snipping Tool mới (Windows 11)
                "greenshot",
            }
        ),
    ),
    "communication": (
        "blacklisted_process",
        frozenset(
            {
                "zalo",
                "telegram",
                "discord",
                "messenger",
                "skype",
                "slack",
                "ms-teams",
                "teams",
                "whatsapp",
                "zoom",
                "viber",
                "chatgpt",
            }
        ),
    ),
}

#: Chuỗi nhà sản xuất/mẫu máy của phần cứng ảo hóa (registry BIOS / DMI)
VM_MARKERS = (
    "vmware",
    "virtualbox",
    "innotek",
    "qemu",
    "kvm",
    "xen",
    "parallels",
    "bochs",
    "virtual machine",
    "hvm domu",
)


def normalize(name: str) -> str:
    n = name.strip().lower().rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
    return n[:-4] if n.endswith(".exe") else n


def load_rules(path: Path | None) -> dict[str, tuple[str, frozenset[str]]]:
    """Tệp JSON: {"loại": {"kind": "...", "processes": ["..."]}} — ghi đè/ bổ sung danh mục mặc định."""
    rules = dict(DEFAULT_RULES)
    if path is None:
        return rules
    data = json.loads(path.read_text("utf-8"))
    allowed = {"remote_desktop", "screen_capture", "blacklisted_process"}
    for cat, spec in data.items():
        kind = str(spec.get("kind", "blacklisted_process"))
        if kind not in allowed:
            raise ValueError(f"kind không hợp lệ cho '{cat}': {kind}")
        rules[str(cat)] = (kind, frozenset(normalize(p) for p in spec.get("processes", [])))
    return rules
