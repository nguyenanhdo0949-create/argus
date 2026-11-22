"""Watermark ẩn cho bản đề thi: DCT trải phổ (spread spectrum) + đồng bộ theo ô, giải mã mù.

Nhúng (ảnh trang đề đã dàn, độ sáng Y):
- Chia khối 8×8, DCT-II trực chuẩn. Mỗi khối mang 1 bit của tải tin: cộng s·α_b·c_k vào K hệ số dải
  giữa (c_k ∈ {±1} là "chip" theo khóa bí mật, s = ±1 theo bit và dấu ngẫu nhiên của ô).
- α_b theo che lấp thị giác: khối nhiều nét chữ (độ lệch chuẩn cao) chịu được thay đổi lớn hơn; nền giấy
  trắng chỉ nhận mức tối thiểu. Trước khi nhúng, nền 255 được đưa về 252 để biến đổi không bị cắt ngọn.
- Ô (tile) T×T khối = 128×128 px lặp lại khắp trang; mỗi vị trí trong ô gán cố định cho một bit (hoán vị
  theo khóa) ⇒ mỗi bit lặp hàng trăm lần trên trang.

Giải mã (không cần bản gốc):
- Thử 64 độ lệch pixel (0..7)²; với mỗi độ lệch, tương quan mỗi khối với chip ⇒ cộng dồn theo vị trí
  trong ô (bất biến với pha ô) ⇒ thử T² pha ô ⇒ bit = dấu của tổng mềm ⇒ kiểm CRC-32.
- Bền với nén JPEG, cộng nhiễu, đổi kích thước rồi đưa về khổ gốc, cắt xén bất kỳ (≥ vài ô còn lại),
  thay đổi độ tương phản (giải mã theo dấu). KHÔNG bền với chụp nghiêng phối cảnh chưa nắn thẳng và
  in–quét chất lượng thấp — xem docs/evaluation/watermark.md.

Tải tin 64 bit = mã bản in 32 bit + CRC-32 ⇒ xác suất giải mã nhầm < 1e-5 trên toàn bộ phép thử.
"""

from __future__ import annotations

import hashlib
import zlib
from dataclasses import dataclass

import numpy as np
from scipy.fft import dctn, idctn
from scipy.ndimage import median_filter

B = 8  # cạnh khối
FLAT_STD = 6.0  # khối "nền" (độ lệch chuẩn thấp) nhận thêm kênh DC
T = 16  # cạnh ô (số khối)
N_BITS = 64
#: Hệ số dải giữa (hàng, cột) trong khối 8×8 — tránh DC/tần thấp (lộ) và tần cao (JPEG xóa)
BAND = ((1, 2), (2, 1), (2, 2), (1, 3), (3, 1), (2, 3), (3, 2), (0, 3), (3, 0), (1, 4), (4, 1))


@dataclass(frozen=True)
class Keyed:
    chips: np.ndarray  # (K,) ±1
    cell_bit: np.ndarray  # (T*T,) chỉ số bit của từng vị trí trong ô
    cell_sign: np.ndarray  # (T*T,) ±1


def keyed(key: bytes) -> Keyed:
    seed = int.from_bytes(hashlib.sha256(b"argus-wm-v1|" + key).digest()[:8], "big")
    rng = np.random.default_rng(seed)
    chips = rng.choice([-1.0, 1.0], size=len(BAND))
    cell_bit = rng.permutation(np.arange(T * T) % N_BITS)
    cell_sign = rng.choice([-1.0, 1.0], size=T * T)
    return Keyed(chips, cell_bit, cell_sign)


def payload_bits(copy_id: int) -> np.ndarray:
    if not 0 <= copy_id < 2**32:
        raise ValueError("Mã bản in phải là số 32 bit không âm")
    raw = copy_id.to_bytes(4, "big")
    crc = zlib.crc32(raw).to_bytes(4, "big")
    return np.unpackbits(np.frombuffer(raw + crc, np.uint8)).astype(np.int8)


def bits_to_copy_id(bits: np.ndarray) -> int | None:
    data = np.packbits(bits.astype(np.uint8)).tobytes()
    return (
        int.from_bytes(data[:4], "big")
        if zlib.crc32(data[:4]).to_bytes(4, "big") == data[4:]
        else None
    )


def to_luma(img: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
    """(Y, CbCr hoặc None) theo BT.601, float64."""
    a = np.asarray(img, np.float64)
    if a.ndim == 2:
        return a, None
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = -0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 0.5 * r - 0.418688 * g - 0.081312 * b
    return y, np.stack([cb, cr], axis=-1)


def from_luma(y: np.ndarray, cbcr: np.ndarray | None) -> np.ndarray:
    if cbcr is None:
        return np.clip(np.rint(y), 0, 255).astype(np.uint8)
    cb, cr = cbcr[..., 0], cbcr[..., 1]
    r = y + 1.402 * cr
    g = y - 0.344136 * cb - 0.714136 * cr
    b = y + 1.772 * cb
    return np.clip(np.rint(np.stack([r, g, b], axis=-1)), 0, 255).astype(np.uint8)


def _blocks(y: np.ndarray, dy: int = 0, dx: int = 0) -> tuple[np.ndarray, int, int]:
    h, w = (y.shape[0] - dy) // B, (y.shape[1] - dx) // B
    v = y[dy : dy + h * B, dx : dx + w * B].reshape(h, B, w, B).transpose(0, 2, 1, 3)
    return v, h, w


def embed(
    img: np.ndarray,
    copy_id: int,
    key: bytes,
    *,
    strength: float = 6.0,
    floor: float = 1.0,
    dc: float = 2.0,
    paper: float = 250.0,
) -> np.ndarray:
    """Trả về ảnh đã nhúng (uint8, cùng kích thước). strength/floor: biên độ hệ số ở vùng chữ/nền."""
    k = keyed(key)
    bits = payload_bits(copy_id)
    y, cbcr = to_luma(img)
    y = y * (paper / 255.0)  # chừa khoảng trên cho biến đổi dương ở nền trắng
    blocks, h, w = _blocks(y)
    coef = dctn(blocks, type=2, norm="ortho", axes=(2, 3))
    activity = blocks.std(axis=(2, 3))
    alpha = floor + (strength - floor) * np.minimum(1.0, activity / 40.0)
    bi, bj = np.meshgrid(np.arange(h) % T, np.arange(w) % T, indexing="ij")
    cell = (bi * T + bj).ravel()
    s = ((2.0 * bits[k.cell_bit[cell]] - 1.0) * k.cell_sign[cell]).reshape(h, w)
    for (u, v), c in zip(BAND, k.chips, strict=True):
        coef[:, :, u, v] += s * alpha * c
    # Kênh DC: khối nền phẳng dịch độ sáng trung bình ±dc mức — JPEG lượng tử DC rất mịn (bước 8–16 ứng
    # với 1–2 mức độ sáng) nên kênh này sống sót khi JPEG đã xóa sạch hệ số dải giữa ở vùng giấy trắng.
    # Nền 250 + 2 ⇒ DC = 8·252 và 8·248: bội của 8 và 16 ⇒ giữ nguyên ở JPEG Q75 và Q50.
    flat = activity < FLAT_STD
    spatial = idctn(coef, type=2, norm="ortho", axes=(2, 3))
    spatial += (np.where(flat, s * dc, 0.0))[:, :, None, None]
    out = y.copy()
    out[: h * B, : w * B] = spatial.transpose(0, 2, 1, 3).reshape(h * B, w * B)
    return from_luma(out, cbcr)


@dataclass(frozen=True)
class Extraction:
    copy_id: int | None
    confidence: float  # độ lớn tín hiệu trung bình/độ lệch chuẩn (≥ ~4: chắc chắn)
    offset: tuple[int, int]
    phase: tuple[int, int]
    blocks: int


def _cell_sums(y: np.ndarray, k: Keyed, dy: int, dx: int) -> tuple[np.ndarray, int]:
    blocks, h, w = _blocks(y, dy, dx)
    if h == 0 or w == 0:
        return np.zeros(T * T), 0
    coef = dctn(blocks, type=2, norm="ortho", axes=(2, 3))
    band = np.stack([coef[:, :, u, v] for u, v in BAND], axis=-1)
    corr = band @ k.chips
    # Chuẩn hóa TỪNG KHỐI theo năng lượng dải giữa của chính nó: khối nền (chỉ có tín hiệu) cho giá trị
    # gần ±K, khối chữ (nhiễu nền lớn) chỉ ~±√K ⇒ không để vài khối chữ đậm lấn át; bất biến tương phản.
    rms = np.sqrt((band**2).mean(axis=-1))
    corr = corr / np.maximum(rms, 0.5)
    # Kênh DC: phần dư của độ sáng trung bình khối so với trung vị 3×3 lân cận, chỉ ở khối phẳng
    mean = blocks.mean(axis=(2, 3))
    resid = mean - median_filter(mean, size=3, mode="nearest")
    flat = blocks.std(axis=(2, 3)) < FLAT_STD + 4.0
    dcv = np.where(flat, np.clip(resid / 2.0, -1.5, 1.5), 0.0) * len(BAND)
    bi, bj = np.meshgrid(np.arange(h) % T, np.arange(w) % T, indexing="ij")
    return np.bincount((bi * T + bj).ravel(), weights=(corr + dcv).ravel(), minlength=T * T), h * w


def extract(
    img: np.ndarray, key: bytes, *, size: tuple[int, int] | None = None, top_offsets: int = 6
) -> Extraction:
    """Giải mã mù. size=(rộng, cao) gốc của trang ⇒ đưa ảnh về đúng khổ trước (sau khi bị đổi cỡ)."""
    from PIL import Image

    a = np.asarray(img)
    if size is not None and (a.shape[1], a.shape[0]) != size:
        a = np.asarray(Image.fromarray(a).resize(size, Image.Resampling.LANCZOS))
    y, _ = to_luma(a)
    k = keyed(key)
    cand = []
    for dy in range(B):
        for dx in range(B):
            sums, n = _cell_sums(y, k, dy, dx)
            cand.append((float(np.abs(sums).sum()), dy, dx, sums, n))
    cand.sort(key=lambda t: -t[0])
    best: Extraction | None = None
    grid = np.arange(T * T).reshape(T, T)
    for _, dy, dx, sums, n in cand[:top_offsets]:
        for pi in range(T):
            for pj in range(T):
                # Vị trí trong ô của khối (i, j) trên ảnh cắt = ((i + pi) mod T, (j + pj) mod T) của ảnh gốc
                orig = np.roll(np.roll(grid, -pi, axis=0), -pj, axis=1).ravel()
                soft = np.bincount(
                    k.cell_bit[orig], weights=sums * k.cell_sign[orig], minlength=N_BITS
                )
                bits = (soft > 0).astype(np.int8)
                cid = bits_to_copy_id(bits)
                conf = float(np.abs(soft).mean() / (np.abs(soft).std() + 1e-9))
                if cid is not None and (
                    best is None or best.copy_id is None or conf > best.confidence
                ):
                    best = Extraction(cid, round(conf, 3), (dy, dx), (pi, pj), n)
    if best is not None:
        return best
    _, dy, dx, _, n = cand[0]
    return Extraction(None, 0.0, (dy, dx), (0, 0), n)


def scale_candidates(img: np.ndarray, max_candidates: int = 6) -> list[float]:
    """Ứng viên tỉ lệ thu/phóng từ chu kỳ lặp của ô watermark (T·B = 128 px) — tự tương quan theo trục
    ngang của phần dư thông cao (trục dọc dễ bị chu kỳ dòng chữ đánh lừa). Kèm các ước số 1/2, 1/3 vì
    đỉnh hài bậc cao đôi khi nổi hơn; CRC-32 khi giải mã sẽ loại ứng viên sai."""
    y, _ = to_luma(np.asarray(img))
    r = np.clip(y - median_filter(y, size=5), -8, 8)
    r -= r.mean()
    ac = np.fft.irfft2(np.abs(np.fft.rfft2(r)) ** 2, s=r.shape)[0, :]
    ac = ac / (ac[0] + 1e-12)
    period = T * B
    lo, hi = int(0.4 * period), min(int(2.6 * period), len(ac) // 2)
    if hi <= lo + 2:
        return []
    seg = ac[lo:hi]
    peaks = [i for i in range(1, len(seg) - 1) if seg[i] >= seg[i - 1] and seg[i] >= seg[i + 1]]
    peaks.sort(key=lambda i: -seg[i])
    out: list[float] = []
    for i in peaks[:3]:
        lag = lo + i
        for div in (1, 2, 3):
            sc = lag / div / period
            if 0.4 <= sc <= 2.6 and all(abs(sc - o) > 0.02 for o in out):
                out.append(round(sc, 4))
    return out[:max_candidates]


def trace(
    img: np.ndarray, key: bytes, *, sizes: list[tuple[int, int]] | None = None
) -> tuple[Extraction, str]:
    """Truy vết từ ảnh rò rỉ: thử (1) đưa về các khổ trang đã phát hành, (2) nguyên trạng, (3) các tỉ lệ
    ước lượng từ chu kỳ ô. Trả về kết quả đầu tiên qua CRC kèm cách đã dùng."""
    from PIL import Image

    a = np.asarray(img)
    for size in sizes or []:
        r = extract(a, key, size=size)
        if r.copy_id is not None:
            return r, f"khổ {size[0]}×{size[1]}"
    r = extract(a, key)
    if r.copy_id is not None:
        return r, "nguyên trạng"
    for sc in scale_candidates(a):
        if abs(sc - 1.0) < 0.01:
            continue
        w, h = round(a.shape[1] / sc), round(a.shape[0] / sc)
        r2 = extract(np.asarray(Image.fromarray(a).resize((w, h), Image.Resampling.LANCZOS)), key)
        if r2.copy_id is not None:
            return r2, f"tỉ lệ ước lượng {sc:.3f}"
    return r, "không giải được"
