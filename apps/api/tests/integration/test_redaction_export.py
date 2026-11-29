"""Gói bằng chứng làm mờ (P6.5): ảnh/video được làm mờ, âm thanh bị loại, chữ ký niêm phong vẫn kiểm chứng được."""

from __future__ import annotations

import hashlib
import io
import json
import tempfile
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import cv2
import httpx
import numpy as np
import pytest
from argus_api.modules.evidence import verify_package_bytes

from tests.integration.conftest import login, ok
from tests.integration.helpers import build_exam
from tests.integration.test_edge_flow import EDGE

ROOT = Path(__file__).resolve().parents[4]
SAMPLE = ROOT / "ml" / ".venv" / "Lib" / "site-packages" / "ultralytics" / "assets" / "bus.jpg"
pytestmark = pytest.mark.skipif(
    not (ROOT / "models" / "face_detection_yunet_2023mar.onnx").exists(), reason="cần mô hình YuNet"
)


def _media() -> tuple[bytes, bytes]:
    img = cv2.imread(str(SAMPLE)) if SAMPLE.exists() else np.full((480, 640, 3), 128, np.uint8)
    jpg = cv2.imencode(".jpg", img)[1].tobytes()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "clip.mp4"
        w = cv2.VideoWriter(
            str(path), cv2.VideoWriter.fourcc(*"mp4v"), 8.0, (img.shape[1], img.shape[0])
        )
        for _ in range(6):
            w.write(img)
        w.release()
        return jpg, path.read_bytes()


async def _upload(
    client: httpx.AsyncClient,
    key: dict,
    sid: str,
    kind: str,
    mime: str,
    data: bytes,
    box: list[float] | None = None,
) -> str:
    now = datetime.now(UTC)
    body = {
        "session_id": sid,
        "kind": kind,
        "content_type": mime,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "captured_from": (now - timedelta(seconds=5)).isoformat(),
        "captured_to": now.isoformat(),
    }
    if box:
        body["subject_box"] = box
    pre = ok(await client.post("/api/v1/edge/evidence/presign", headers=key, json=body))
    async with httpx.AsyncClient() as raw:
        assert (
            await raw.put(pre["upload_url"], content=data, headers=pre["headers"])
        ).status_code == 200
    assert (
        ok(await client.post(f"/api/v1/edge/evidence/{pre['evidence_id']}/complete", headers=key))[
            "status"
        ]
        == "VERIFIED"
    )
    return pre["evidence_id"]


async def test_redacted_package(
    client: httpx.AsyncClient, org: SimpleNamespace, ctx: SimpleNamespace, tmp_path: Path
) -> None:
    ex = await build_exam(client, org, candidates=2)
    sid = ex.session["id"]
    edge = ok(
        await client.post(
            "/api/v1/edge-nodes",
            headers=ex.admin,
            json={"site_id": ex.site["id"], "name": EDGE, "room_ids": [ex.room["id"]]},
        )
    )
    key = {
        "X-Edge-Key": ok(
            await client.post(
                "/api/v1/edge/activate", json={"activation_code": edge["activation_code"]}
            )
        )["api_key"]
    }
    ok(
        await client.post(
            f"/api/v1/sessions/{sid}/transitions", headers=ex.coord, json={"action": "schedule"}
        )
    )
    chief = await login(client, org.code, "chief")
    ok(
        await client.post(
            f"/api/v1/sessions/{sid}/transitions", headers=chief, json={"action": "start"}
        )
    )

    # subject_box không hợp lệ (x1 > x2) bị từ chối
    bad = {
        "session_id": sid,
        "kind": "frame",
        "content_type": "image/jpeg",
        "size": 10,
        "sha256": "0" * 64,
        "captured_from": datetime.now(UTC).isoformat(),
        "captured_to": datetime.now(UTC).isoformat(),
        "subject_box": [0.5, 0.1, 0.4, 0.9],
    }
    assert (
        await client.post("/api/v1/edge/evidence/presign", headers=key, json=bad)
    ).status_code == 422

    jpg, mp4 = _media()
    await _upload(client, key, sid, "frame", "image/jpeg", jpg, box=[0.0, 0.0, 0.3, 0.6])
    await _upload(client, key, sid, "clip", "video/mp4", mp4)
    await _upload(client, key, sid, "audio", "audio/wav", b"RIFF" + bytes(2048))
    ok(
        await client.post(
            f"/api/v1/sessions/{sid}/transitions", headers=chief, json={"action": "end"}
        )
    )
    assert ok(await client.post(f"/api/v1/sessions/{sid}/seal", headers=chief))["leaf_count"] == 3

    full = await client.get(f"/api/v1/sessions/{sid}/evidence-package", headers=chief)
    assert full.status_code == 200 and verify_package_bytes(full.content)

    red = await client.get(f"/api/v1/sessions/{sid}/evidence-package?redact=true", headers=chief)
    assert red.status_code == 200 and "redacted" in red.headers["content-disposition"]
    assert verify_package_bytes(red.content)  # gốc Merkle + chữ ký tính từ băm BẢN GỐC vẫn khớp
    with zipfile.ZipFile(io.BytesIO(red.content)) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        assert manifest["redacted"] is True and "REDACTED.md" in zf.namelist()
        leaves = {leaf["kind"]: leaf for leaf in manifest["leaves"]}
        assert leaves["audio"]["file"] is None and leaves["audio"]["excluded"]
        frame = leaves["frame"]
        assert frame["redaction"]["subject_box"] == [0.0, 0.0, 0.3, 0.6]
        assert frame["original_sha256"] == hashlib.sha256(jpg).hexdigest() != frame["sha256"]
        assert leaves["clip"]["redaction"]["frames"] == 6
        if SAMPLE.exists():
            assert frame["redaction"]["faces_obscured"] >= 1  # ảnh mẫu có người ngoài vùng chủ thể

    # Gói làm mờ bị sửa ⇒ kiểm chứng thất bại
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(red.content)) as src, zipfile.ZipFile(buf, "w") as dst:
        for item in src.namelist():
            data = src.read(item)
            dst.writestr(item, data + b"x" if item == frame["file"] else data)
    assert not verify_package_bytes(buf.getvalue())

    # Thiếu mô hình phát hiện khuôn mặt ⇒ 503, không bao giờ xuất bản chưa làm mờ
    saved = ctx.c.settings.models_dir
    ctx.c.settings.models_dir = tmp_path
    try:
        assert (
            await client.get(f"/api/v1/sessions/{sid}/evidence-package?redact=true", headers=chief)
        ).status_code == 503
    finally:
        ctx.c.settings.models_dir = saved
