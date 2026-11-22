"""Cây Merkle theo RFC 9162 (Certificate Transparency v2) — niêm phong bằng chứng (Phần VI.10).

- Băm lá   = SHA-256(0x00 ‖ dữ liệu)       (tách miền lá/nút → chống tấn công tiền ảnh thứ hai)
- Băm nút  = SHA-256(0x01 ‖ trái ‖ phải)
- Cây không cân bằng: tách tại k = lũy thừa 2 lớn nhất nhỏ hơn n (đúng định nghĩa MTH của RFC).
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence


def _sha(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def leaf_hash(data: bytes) -> bytes:
    return _sha(b"\x00" + data)


def node_hash(left: bytes, right: bytes) -> bytes:
    return _sha(b"\x01" + left + right)


def _split(n: int) -> int:
    k = 1
    while k << 1 < n:
        k <<= 1
    return k


def _mth(hashes: Sequence[bytes]) -> bytes:
    n = len(hashes)
    if n == 0:
        return _sha(b"")
    if n == 1:
        return hashes[0]
    k = _split(n)
    return node_hash(_mth(hashes[:k]), _mth(hashes[k:]))


def merkle_root(leaves: Sequence[bytes]) -> bytes:
    """Gốc Merkle của danh sách dữ liệu lá (chưa băm)."""
    return _mth([leaf_hash(d) for d in leaves])


def _path(m: int, hashes: Sequence[bytes]) -> list[bytes]:
    n = len(hashes)
    if n <= 1:
        return []
    k = _split(n)
    if m < k:
        return [*_path(m, hashes[:k]), _mth(hashes[k:])]
    return [*_path(m - k, hashes[k:]), _mth(hashes[:k])]


def inclusion_proof(index: int, leaves: Sequence[bytes]) -> list[bytes]:
    if not 0 <= index < len(leaves):
        raise IndexError("Chỉ số lá ngoài phạm vi")
    return _path(index, [leaf_hash(d) for d in leaves])


def verify_inclusion(
    leaf_data: bytes, index: int, tree_size: int, proof: Sequence[bytes], root: bytes
) -> bool:
    """Thuật toán kiểm chứng đường dẫn bao hàm — RFC 9162 §2.1.3.2."""
    if index >= tree_size or index < 0:
        return False
    fn, sn = index, tree_size - 1
    r = leaf_hash(leaf_data)
    for p in proof:
        if sn == 0:
            return False
        if fn & 1 or fn == sn:
            r = node_hash(p, r)
            if not fn & 1:
                while not fn & 1 and fn != 0:
                    fn >>= 1
                    sn >>= 1
        else:
            r = node_hash(r, p)
        fn >>= 1
        sn >>= 1
    return sn == 0 and r == root
