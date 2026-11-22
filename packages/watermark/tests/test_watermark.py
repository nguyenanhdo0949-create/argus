"""Watermark đề thi: đúng tải tin, khóa sai không giải được, bền với JPEG/cắt/đổi tỉ lệ, sổ đăng ký."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
from argus_watermark import Registry, embed, extract, payload_bits, trace
from argus_watermark.core import bits_to_copy_id
from argus_watermark.sample import exam_page
from PIL import Image

KEY = b"khoa-kiem-thu-0123456789abcdef"


@pytest.fixture(scope="module")
def page() -> np.ndarray:
    return exam_page()


@pytest.fixture(scope="module")
def marked(page: np.ndarray) -> np.ndarray:
    return embed(page, 0x5EED1234, KEY)


def _jpeg(a: np.ndarray, q: int) -> np.ndarray:
    b = io.BytesIO()
    Image.fromarray(a).save(b, "JPEG", quality=q)
    return np.asarray(Image.open(b).convert("RGB"))


def test_payload_crc_roundtrip_and_rejects_corruption() -> None:
    bits = payload_bits(0xDEADBEEF)
    assert len(bits) == 64 and bits_to_copy_id(bits) == 0xDEADBEEF
    bad = bits.copy()
    bad[5] ^= 1
    assert bits_to_copy_id(bad) is None
    with pytest.raises(ValueError):
        payload_bits(2**32)


def test_invisible_enough_and_decodes_clean(page: np.ndarray, marked: np.ndarray) -> None:
    toned = np.rint(page.astype(float) * 250 / 255)  # nền giấy 250 là chủ ý, không tính là nhiễu
    mse = np.mean((toned - marked.astype(float)) ** 2)
    assert 10 * np.log10(255**2 / mse) > 38.0
    assert extract(marked, KEY).copy_id == 0x5EED1234


def test_wrong_key_and_unmarked_page_give_nothing(page: np.ndarray, marked: np.ndarray) -> None:
    assert extract(marked, b"khoa-khac-hoan-toan-9876543210").copy_id is None
    assert extract(page, KEY).copy_id is None


def test_survives_jpeg_and_arbitrary_crop(marked: np.ndarray) -> None:
    assert extract(_jpeg(marked, 50), KEY).copy_id == 0x5EED1234
    assert (
        extract(marked[203:1003, 77:917], KEY).copy_id == 0x5EED1234
    )  # cắt lệch lưới 8 px và lưới ô


def test_trace_unknown_scale_crop_and_jpeg(marked: np.ndarray) -> None:
    h, w = marked.shape[:2]
    small = np.asarray(
        Image.fromarray(marked).resize((int(w * 0.75), int(h * 0.75)), Image.Resampling.BILINEAR)
    )
    res, how = trace(_jpeg(small[40:1000, 25:880], 70), KEY)
    assert res.copy_id == 0x5EED1234 and "tỉ lệ" in how


def test_registry_issue_lookup_persist(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "so.jsonl")
    a = reg.issue(
        exam="PY",
        session="CA1",
        variant="102",
        candidate_code="TS001",
        seat="A1",
        page_size=(1240, 1754),
    )
    b = reg.issue(
        exam="PY",
        session="CA1",
        variant="103",
        candidate_code="TS002",
        seat="A2",
        page_size=(1240, 1754),
    )
    assert a.copy_id != b.copy_id
    again = Registry(tmp_path / "so.jsonl")
    assert len(again) == 2 and again.lookup(b.copy_id) == b and again.page_sizes() == [(1240, 1754)]
