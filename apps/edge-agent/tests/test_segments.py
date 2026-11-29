"""Ghi đoạn stream-copy + cắt clip không mã hóa lại (P2.7) — chạy ffmpeg thật trên video H.264 tổng hợp."""

from __future__ import annotations

import hashlib
import itertools
import subprocess
import time
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np
import pytest
from argus_edge.segments import SegmentRecorder


@pytest.fixture(scope="module")
def source(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """12 giây testsrc H.264, khung khóa mỗi giây (giống camera IP đặt GOP 1 s)."""
    path = tmp_path_factory.mktemp("src") / "cam.mp4"
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=320x240:rate=10",
            "-t",
            "12",
            "-c:v",
            "libx264",
            "-g",
            "10",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
    )
    return path


def _frames(path: Path) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(path))
    out = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        out.append(frame)
    cap.release()
    return out


def test_segments_copy_and_clip_without_reencoding(source: Path, tmp_path: Path) -> None:
    rec = SegmentRecorder("cam-1", str(source), tmp_path / "seg", segment_s=2, realtime_input=True)
    rec.start()
    try:
        deadline = time.time() + 20
        while time.time() < deadline and len(rec.segments()) < 3:
            time.sleep(0.5)
        segs = rec.segments()
        assert len(segs) >= 3, "phải có ít nhất 3 đoạn đã ghi xong"
        for s in segs[:-1]:
            assert 1.5 <= s.end - s.start <= 2.5  # cắt ở khung khóa gần mốc 2 s
        assert all(b.start >= a.start for a, b in itertools.pairwise(segs))

        t0, t1 = segs[0].start + 0.5, segs[1].end - 0.5
        clip = rec.extract(t0, t1, tmp_path / "clips")
        assert clip is not None
        assert clip.mime == "video/mp4" and clip.size > 0
        assert clip.ts_from <= t0 and clip.ts_to >= t1  # không bao giờ ngắn hơn khoảng yêu cầu
        assert clip.sha256 == hashlib.sha256(clip.path.read_bytes()).hexdigest()

        # Không mã hóa lại: khung đầu của clip trùng TỪNG PIXEL với khung đầu của đoạn gốc
        first_seg, first_clip = _frames(segs[0].path)[0], _frames(clip.path)[0]
        assert np.array_equal(first_seg, first_clip)
        expected = sum(len(_frames(s.path)) for s in segs[:2])
        assert abs(len(_frames(clip.path)) - expected) <= 1

        # Khoảng chưa ghi ⇒ không cắt (recorder.py làm thay)
        assert rec.extract(time.time() + 60, time.time() + 70, tmp_path / "clips") is None
    finally:
        rec.stop()
    assert not rec.running

    # Vòng lưu: hết hạn ⇒ xóa mọi đoạn, xóa cả danh sách của lượt ghi đã dừng
    rec.retain_s = 0
    assert rec.prune(now=time.time() + 1) >= 3
    assert not list((tmp_path / "seg").glob("*.ts"))


def test_quota_prunes_oldest_first(source: Path, tmp_path: Path) -> None:
    rec = SegmentRecorder(
        "cam-2", str(source), tmp_path / "seg", segment_s=2, realtime_input=True, quota_mb=0
    )
    rec.start()
    try:
        deadline = time.time() + 20
        while time.time() < deadline and len(rec.segments()) < 2:
            time.sleep(0.5)
    finally:
        rec.stop()
    before = rec.segments()
    assert len(before) >= 2
    # chỉ đủ chỗ cho phần mới hơn (+1 KB dư cho làm tròn)
    rec.quota_mb = (sum(s.path.stat().st_size for s in before[1:]) + 1000) / 1e6
    assert rec.prune() == 1
    assert rec.segments()[0].path == before[1].path  # đoạn cũ nhất bị xóa trước


def test_other_camera_angles_cover_the_same_moment(source: Path, tmp_path: Path) -> None:
    """Vụ việc ở camera trước ⇒ kèm clip cùng khoảnh khắc từ mọi camera khác của phòng (P3.4)."""
    from types import SimpleNamespace

    from argus_edge.agent import EdgeAgent

    recs = {
        cid: SegmentRecorder(cid, str(source), tmp_path / cid, segment_s=2, realtime_input=True)
        for cid in ("cam-front", "cam-back", "cam-side")
    }
    for r in recs.values():
        r.start()
    try:
        deadline = time.time() + 25
        while time.time() < deadline and min(len(r.segments()) for r in recs.values()) < 3:
            time.sleep(0.5)
    finally:
        for r in recs.values():
            r.stop()
    workers = {cid: SimpleNamespace(segments=r) for cid, r in recs.items()}
    workers["cam-usb"] = SimpleNamespace(segments=None)  # camera USB: không có đoạn ⇒ bỏ qua
    rt = SimpleNamespace(workers=workers)
    agent = SimpleNamespace(
        settings=SimpleNamespace(evidence_all_angles=True, evidence_from_segments=True)
    )
    segs = recs["cam-front"].segments()
    t0, t1 = segs[0].start + 0.5, segs[1].end - 0.5
    angles = EdgeAgent._angle_clips(agent, rt, "cam-front", t0, t1, tmp_path / "clips")  # type: ignore[arg-type]
    assert sorted(cid for cid, _ in angles) == ["cam-back", "cam-side"]
    for _, clip in angles:
        assert clip.mime == "video/mp4" and clip.size > 0
        assert (
            clip.ts_from <= t0 + 0.5 and clip.ts_to >= t1 - 0.5
        )  # lệch vài ms giữa các tiến trình ghi
    agent.settings.evidence_all_angles = False
    assert EdgeAgent._angle_clips(agent, rt, "cam-front", t0, t1, tmp_path / "clips") == []  # type: ignore[arg-type]
