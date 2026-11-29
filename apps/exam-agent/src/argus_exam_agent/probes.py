"""Đầu dò hệ thống (thư viện chuẩn + ctypes). Mỗi đầu dò trả None khi nền tảng không hỗ trợ — không đoán.

Quyền riêng tư: danh sách tiến trình chỉ được so khớp TẠI MÁY với danh mục cấm; chỉ tên tiến trình khớp
mới rời máy. Clipboard: chỉ đọc SỐ THỨ TỰ thay đổi (GetClipboardSequenceNumber), không đọc nội dung.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from argus_exam_agent.rules import VM_MARKERS, normalize


@dataclass(frozen=True)
class Snapshot:
    processes: frozenset[str]
    monitors: int | None
    remote_session: bool | None
    clipboard_seq: int | None


class SystemProbe:
    """Đầu dò thật của máy đang chạy."""

    def snapshot(self) -> Snapshot:
        return Snapshot(
            frozenset(self.processes()),
            self.monitors(),
            self.remote_session(),
            self.clipboard_seq(),
        )

    # ── Tiến trình ──
    def processes(self) -> set[str]:
        if sys.platform == "win32":
            return {normalize(n) for n in _toolhelp_names()}
        ps = shutil.which("ps")  # Linux/macOS: đường dẫn tuyệt đối, không phụ thuộc PATH lúc chạy
        if ps is None:
            return set()
        try:
            out = subprocess.run(  # noqa: S603 — lệnh cố định, không có dữ liệu ngoài
                [ps, "-A", "-o", "comm="], capture_output=True, text=True, timeout=10, check=False
            ).stdout
        except (OSError, subprocess.TimeoutExpired):
            return set()
        return {normalize(line) for line in out.splitlines() if line.strip()}

    # ── Màn hình / phiên từ xa / clipboard (Windows) ──
    def monitors(self) -> int | None:
        if sys.platform != "win32":
            return None
        import ctypes

        return int(ctypes.windll.user32.GetSystemMetrics(80))  # SM_CMONITORS

    def remote_session(self) -> bool | None:
        if sys.platform != "win32":
            return None
        import ctypes

        return bool(ctypes.windll.user32.GetSystemMetrics(0x1000))  # SM_REMOTESESSION

    def clipboard_seq(self) -> int | None:
        if sys.platform != "win32":
            return None
        import ctypes

        return int(ctypes.windll.user32.GetClipboardSequenceNumber())

    # ── Máy ảo (một lần lúc khởi động) ──
    def vm_marker(self) -> str | None:
        texts = _bios_strings()
        joined = " | ".join(texts).lower()
        return next((m for m in VM_MARKERS if m in joined), None)


def _toolhelp_names() -> list[str]:
    # API Toolhelp32 chỉ có trên Windows; điều kiện này cũng để mypy trên Linux bỏ qua phần dưới
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return []
    names: list[str] = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            names.append(entry.szExeFile)
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return names


def _bios_strings() -> list[str]:
    if sys.platform == "win32":
        import winreg

        out = []
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS"
            ) as k:
                for name in (
                    "SystemManufacturer",
                    "SystemProductName",
                    "BIOSVendor",
                    "BaseBoardManufacturer",
                ):
                    try:
                        out.append(str(winreg.QueryValueEx(k, name)[0]))
                    except OSError:
                        continue
        except OSError:
            return []
        return out
    base = Path("/sys/class/dmi/id")
    return [
        p.read_text(errors="replace").strip()
        for p in (base / "sys_vendor", base / "product_name", base / "bios_vendor")
        if p.exists()
    ]
