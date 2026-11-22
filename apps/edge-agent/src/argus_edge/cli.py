"""Dòng lệnh Edge Agent: activate · run · replay · bench · doctor."""

from __future__ import annotations

import json
import logging
import statistics
import time
from pathlib import Path

import typer
from argus_contracts import EdgeSessionConfig

from argus_edge.settings import EdgeSettings

app = typer.Typer(help="ARGUS Edge Agent — giám sát thi tại chỗ", no_args_is_help=True)


def _log(verbose: bool) -> None:
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, format="%(asctime)s %(levelname)-7s %(threadName)-10s %(message)s")


@app.command()
def activate(code: str = typer.Argument(..., help="Mã kích hoạt 1 lần (XXXX-XXXX-XXXX) từ Console"), core: str | None = None) -> None:
    """Kích hoạt Edge với Core; lưu khóa API vào thư mục dữ liệu (không in ra màn hình)."""
    from argus_edge.client import CoreClient

    s = EdgeSettings()
    client = CoreClient(core or s.core_url, None, verify=s.verify_tls)
    res = client.activate(code)
    s.save_key(res["api_key"])
    typer.echo(f"✓ Đã kích hoạt Edge '{res['name']}' (id {res['edge_id']}). Khóa lưu tại {s.key_file}")


@app.command()
def run(duration: float | None = typer.Option(None, help="Dừng sau N giây (kiểm thử)"), verbose: bool = False) -> None:
    """Chạy Edge Agent: nhận ca thi, giám sát camera, gửi sự kiện & bằng chứng lên Core."""
    from argus_edge.agent import EdgeAgent
    from argus_edge.client import CoreClient
    from argus_edge.models import load_models
    from argus_edge.store import Store

    _log(verbose)
    s = EdgeSettings()
    key = s.load_key()
    if not key:
        raise typer.BadParameter("Chưa kích hoạt — chạy: argus-edge activate <mã>")
    models = load_models(s.models_dir, s.provider, facemesh=s.facemesh, identity=s.identity)
    agent = EdgeAgent(s, CoreClient(s.core_url, key, timeout_s=s.timeout_s, verify=s.verify_tls), Store(s.data_dir / "edge.db"), models)
    typer.echo(f"ARGUS Edge '{s.name}' · {agent.provider} · mô hình: {', '.join(models.versions)}")
    try:
        agent.run(duration)
    except KeyboardInterrupt:
        agent.stop.set()


@app.command()
def replay(
    video: Path,
    config: Path | None = typer.Option(None, help="EdgeSessionConfig JSON (mặc định: camera chưa hiệu chuẩn, ghế ảo)"),
    fps: float = 8.0,
    out: Path | None = typer.Option(None, help="Ghi video chú thích (.mp4)"),
    events: Path | None = typer.Option(None, help="Ghi sự kiện JSONL"),
    provider: str = "auto",
    no_face: bool = False,
    t0: float | None = typer.Option(None, help="Mốc thời gian (epoch giây) của khung đầu — cố định để tái lập/đánh giá"),
) -> None:
    """Phát lại một video qua toàn bộ pipeline (ngoại tuyến, tái lập)."""
    from argus_edge.models import load_models
    from argus_edge.replay import replay as do_replay

    _log(False)
    s = EdgeSettings()
    models = load_models(s.models_dir, provider, facemesh=not no_face, identity=False)
    cfg = EdgeSessionConfig.model_validate_json(config.read_text("utf-8")) if config else None
    rep = do_replay(video, models, config=cfg, fps=fps, out_video=out, out_jsonl=events, t0=t0, progress=lambda i, n: typer.echo(f"  … {i}/{n} khung", err=True))
    typer.echo(json.dumps({
        "frames": rep.frames,
        "video_seconds": round(rep.video_seconds, 1),
        "proc_fps": round(rep.proc_fps, 1),
        "timings_ms": rep.timings_ms,
        "events": len(rep.events),
        "active_by_behavior": rep.by_behavior,
    }, ensure_ascii=False, indent=2))


@app.command()
def bench(provider: str = "auto", n: int = 30, image: Path | None = None) -> None:
    """Đo độ trễ suy luận từng mô hình trên phần cứng hiện tại."""
    import cv2
    import numpy as np
    from argus_vision.runtime import active_provider

    from argus_edge.models import load_models

    s = EdgeSettings()
    m = load_models(s.models_dir, provider, facemesh=False, identity=False)
    img = cv2.imread(str(image)) if image else (np.random.default_rng(0).random((1080, 1920, 3)) * 255).astype(np.uint8)
    rows = {}
    for name, fn, arg in (("pose@640", m.pose, img), ("detect@640", m.frame_detector, img), ("roi@320", m.roi_detector, img[300:700, 600:1000])):
        if fn is None:
            continue
        fn(arg)  # khởi động (biên dịch đồ thị GPU)
        ts = []
        for _ in range(n):
            t = time.perf_counter()
            fn(arg)
            ts.append((time.perf_counter() - t) * 1000)
        rows[name] = {"median_ms": round(statistics.median(ts), 2), "p95_ms": round(sorted(ts)[int(0.95 * (n - 1))], 2)}
    typer.echo(json.dumps({"provider": active_provider(m.pose.session), "results": rows}, indent=2))


@app.command()
def doctor() -> None:
    """Kiểm tra mô hình, GPU, ffmpeg, kết nối Core."""
    import imageio_ffmpeg
    from argus_vision.runtime import available_providers

    s = EdgeSettings()
    checks: list[tuple[str, bool, str]] = []
    for f in ("yolo11n-pose.onnx", "yolo11s-roi320.onnx", "yolo11n.onnx", "face_detection_yunet_2023mar.onnx", "face_recognition_sface_2021dec.onnx", "face_landmarker.task"):
        checks.append((f"mô hình {f}", (s.models_dir / f).exists(), str(s.models_dir / f)))
    prov = available_providers()
    checks.append(("GPU (CUDA/DirectML)", any(p in prov for p in ("CUDAExecutionProvider", "DmlExecutionProvider")), ", ".join(prov)))
    try:
        checks.append(("ffmpeg", True, imageio_ffmpeg.get_ffmpeg_exe()))
    except Exception as exc:  # pragma: no cover
        checks.append(("ffmpeg", False, str(exc)))
    key = s.load_key()
    checks.append(("đã kích hoạt", bool(key), str(s.key_file)))
    if key:
        from argus_edge.client import CoreClient, CoreRejected, CoreUnavailable

        try:
            who = CoreClient(s.core_url, key, verify=s.verify_tls).whoami()
            checks.append(("kết nối Core", True, f"{s.core_url} · edge {who.get('name')}"))
        except (CoreUnavailable, CoreRejected) as exc:
            checks.append(("kết nối Core", False, str(exc)))
    for name, ok, info in checks:
        typer.echo(f"{'✓' if ok else '✗'} {name:<40} {info}")
    raise typer.Exit(0 if all(ok for name, ok, _ in checks if not name.startswith("mô hình face_landmarker")) else 1)


if __name__ == "__main__":
    app()
