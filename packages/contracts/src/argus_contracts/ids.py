"""UUIDv7 (RFC 9562) — định danh sắp xếp được theo thời gian, dùng cho sự kiện và bản ghi.

Python 3.12 chưa có `uuid.uuid7()` (có từ 3.14) nên tự hiện thực theo đúng bố cục bit:
48 bit unix_ts_ms | 4 bit version=7 | 12 bit rand_a | 2 bit variant=0b10 | 62 bit rand_b
"""

from __future__ import annotations

import os
import threading
import time
import uuid

_lock = threading.Lock()
_last_ms = 0
_counter = 0


def uuid7() -> uuid.UUID:
    """Sinh UUIDv7; trong cùng một mili-giây dùng bộ đếm 12 bit để giữ thứ tự tăng."""
    global _last_ms, _counter
    with _lock:
        ms = time.time_ns() // 1_000_000
        if ms <= _last_ms:
            _counter += 1
            if _counter > 0xFFF:  # tràn bộ đếm → mượn mili-giây kế tiếp
                _last_ms += 1
                _counter = 0
            ms = _last_ms
        else:
            _last_ms = ms
            _counter = (
                int.from_bytes(os.urandom(2), "big") & 0x3FF
            )  # bắt đầu ngẫu nhiên, chừa chỗ tăng
        rand_a = _counter
    rand_b = int.from_bytes(os.urandom(8), "big") & ((1 << 62) - 1)
    value = (ms & ((1 << 48) - 1)) << 80 | 0x7 << 76 | rand_a << 64 | 0b10 << 62 | rand_b
    return uuid.UUID(int=value)


def uuid7_timestamp_ms(u: uuid.UUID) -> int:
    """Lấy lại mốc thời gian (ms) từ một UUIDv7."""
    return u.int >> 80
