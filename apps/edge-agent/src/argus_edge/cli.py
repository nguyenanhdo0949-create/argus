"""Dòng lệnh Edge Agent: activate · run · replay · audio-replay · rf-sim · rf-replay · bench · doctor."""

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


def _log(verbose: bool, log_file: Path | None = None) -> None:
    """Nhật ký ra stderr; thêm tệp xoay vòng hằng ngày (giữ 14 ngày) khi chạy nền — Task Scheduler/systemd không giữ stdout."""
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_file is not None:
        from logging.handlers import TimedRotatingFileHandler

        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(
            TimedRotatingFileHandler(log_file, when="midnight", backupCount=14, encoding="utf-8")
        )
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(threadName)-10s %(message)s",
        handlers=handlers,
        force=True,
    )


@app.command()
def activate(
    code: str = typer.Argument(..., help="Mã kích hoạt 1 lần (XXXX-XXXX-XXXX) từ Console"),
    core: str | None = None,
) -> None:
    """Kích hoạt Edge với Core; lưu khóa API + chứng chỉ client mTLS vào thư mục dữ liệu (không in ra)."""
    from argus_edge import pki
    from argus_edge.client import CoreClient

    s = EdgeSettings()
    key_pem, csr = pki.new_key_and_csr()  # khóa riêng sinh tại chỗ, không gửi đi
    client = CoreClient(core or s.core_url, None, verify=s.tls_verify())
    res = client.activate(code, csr)
    s.save_key(res["api_key"])
    if res.get("client_cert_pem"):
        pki.save(s.data_dir, key_pem, res["client_cert_pem"], res["ca_cert_pem"])
        typer.echo(
            f"✓ Đã nhận chứng chỉ client mTLS (hạn {res['cert_not_after']}) — lưu tại {s.data_dir}"
        )
    typer.echo(
        f"✓ Đã kích hoạt Edge '{res['name']}' (id {res['edge_id']}). Khóa lưu tại {s.key_file}"
    )


@app.command()
def run(
    duration: float | None = typer.Option(None, help="Dừng sau N giây (kiểm thử)"),
    verbose: bool = False,
    log_file: Path | None = typer.Option(
        None, help="Ghi thêm nhật ký vào tệp (xoay vòng hằng ngày, giữ 14 ngày)"
    ),
) -> None:
    """Chạy Edge Agent: nhận ca thi, giám sát camera, gửi sự kiện & bằng chứng lên Core."""
    from argus_edge.agent import EdgeAgent
    from argus_edge.client import CoreClient
    from argus_edge.models import load_models
    from argus_edge.store import Store

    _log(verbose, log_file)
    s = EdgeSettings()
    key = s.load_key()
    if not key:
        raise typer.BadParameter("Chưa kích hoạt — chạy: argus-edge activate <mã>")
    models = load_models(
        s.models_dir,
        s.provider,
        facemesh=s.facemesh,
        identity=s.identity,
        precision=s.model_precision,
    )
    from argus_edge import pki

    agent = EdgeAgent(
        s,
        CoreClient(
            s.core_url,
            key,
            timeout_s=s.timeout_s,
            verify=s.tls_verify(),
            cert=pki.client_cert(s.data_dir),
        ),
        Store(s.data_dir / "edge.db"),
        models,
    )
    typer.echo(f"ARGUS Edge '{s.name}' · {agent.provider} · mô hình: {', '.join(models.versions)}")
    try:
        agent.run(duration)
    except KeyboardInterrupt:
        agent.stop.set()


@app.command()
def replay(
    video: Path,
    config: Path | None = typer.Option(
        None, help="EdgeSessionConfig JSON (mặc định: camera chưa hiệu chuẩn, ghế ảo)"
    ),
    fps: float = 8.0,
    out: Path | None = typer.Option(None, help="Ghi video chú thích (.mp4)"),
    events: Path | None = typer.Option(None, help="Ghi sự kiện JSONL"),
    provider: str = "auto",
    no_face: bool = False,
    t0: float | None = typer.Option(
        None, help="Mốc thời gian (epoch giây) của khung đầu — cố định để tái lập/đánh giá"
    ),
) -> None:
    """Phát lại một video qua toàn bộ pipeline (ngoại tuyến, tái lập)."""
    from argus_edge.models import load_models
    from argus_edge.replay import replay as do_replay

    _log(False)
    s = EdgeSettings()
    models = load_models(
        s.models_dir, provider, facemesh=not no_face, identity=False, precision=s.model_precision
    )
    cfg = EdgeSessionConfig.model_validate_json(config.read_text("utf-8")) if config else None
    rep = do_replay(
        video,
        models,
        config=cfg,
        fps=fps,
        out_video=out,
        out_jsonl=events,
        t0=t0,
        progress=lambda i, n: typer.echo(f"  … {i}/{n} khung", err=True),
    )
    typer.echo(
        json.dumps(
            {
                "frames": rep.frames,
                "video_seconds": round(rep.video_seconds, 1),
                "proc_fps": round(rep.proc_fps, 1),
                "timings_ms": rep.timings_ms,
                "events": len(rep.events),
                "active_by_behavior": rep.by_behavior,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


@app.command("audio-replay")
def audio_replay(
    wav: Path,
    mode: str = typer.Option(
        "hall", help="hall (mảng mic, nhiều kênh) | remote (1 kênh, máy thí sinh)"
    ),
    array: str = typer.Option(
        "circular:4:0.1", help="circular:<n>:<bán kính m> | linear:<n>:<khoảng cách m>"
    ),
    pose: str = typer.Option("4,0.3,90", help="x,y,hướng của mảng trong sơ đồ phòng"),
    sector: str | None = typer.Option("-90,90", help="Dải góc hợp lệ, vd -90,90"),
    config: Path | None = typer.Option(
        None, help="EdgeSessionConfig JSON (lấy tọa độ ghế); mặc định lưới ghế ảo 5×6"
    ),
    enroll: Path | None = typer.Option(
        None, help="remote: file giọng đăng ký của thí sinh (≥ 6 s lời nói)"
    ),
    t0: float = typer.Option(0.0, help="Mốc thời gian của mẫu đầu (giây)"),
) -> None:
    """Phân tích một file WAV ngoại tuyến (tái lập): hall → V09 kèm ghế theo hướng nguồn; remote → V15."""
    from argus_audio import (
        HallAudioMonitor,
        RemoteAudioMonitor,
        SecondVoiceDetector,
        load_vad,
        speech_segments,
    )
    from argus_audio.io import load_mono_16k, read_wav, resample

    from argus_edge.audio import finding_to_emission, parse_array, parse_pose, parse_sector

    s = EdgeSettings()
    cfg = EdgeSessionConfig.model_validate_json(config.read_text("utf-8")) if config else None
    if mode == "hall":
        x, sr = read_wav(wav)
        x = resample(x, sr, 16_000)
        arr = parse_array(array)
        if x.shape[0] != arr.m:
            raise typer.BadParameter(f"File có {x.shape[0]} kênh, mảng {array} cần {arr.m}")
        seats = (
            [(st.label, st.x_m, st.y_m) for st in cfg.seats]
            if cfg
            else [
                (f"{chr(65 + r)}{c + 1}", 1.0 + 1.2 * c, 1.5 + 1.1 * r)
                for r in range(5)
                for c in range(6)
            ]
        )
        found = HallAudioMonitor(arr, parse_pose(pose), seats, sector=parse_sector(sector)).analyze(
            x, t0=t0
        )
    elif mode == "remote":
        mono = load_mono_16k(wav)
        vad = load_vad(s.models_dir)
        det = SecondVoiceDetector()
        profile = None
        if enroll is not None:
            ref = load_mono_16k(enroll)
            profile = det.enroll(ref, speech_segments(vad.probs(ref), vad.hop_s))
        found = RemoteAudioMonitor(vad, det, profile).analyze(mono, t0=t0)
    else:
        raise typer.BadParameter("mode phải là hall hoặc remote")
    out = []
    for f in found:
        em = finding_to_emission(f, config=cfg)
        out.append(
            {
                "kind": f.kind,
                "start_s": f.start_s,
                "end_s": f.end_s,
                "confidence": f.confidence,
                "azimuth_deg": f.azimuth_deg,
                "beam_seats": [sid for sid, _ in f.seats[:6]],
                "behavior": em.behavior.value,
                "seat": em.seat_label,
                "features": f.features,
            }
        )
    typer.echo(json.dumps(out, ensure_ascii=False, indent=2))


def _sensor_map(specs: list[str]) -> dict[str, tuple[float, float]]:
    from argus_edge.rf import parse_xy

    out = {}
    for spec in specs:
        sid, _, xy = spec.partition("=")
        out[sid] = parse_xy(xy)
    return out


@app.command("rf-sim")
def rf_sim(
    out: Path,
    config: Path = typer.Option(..., help="EdgeSessionConfig JSON (ghế + giờ bắt đầu ca)"),
    sensor: list[str] = typer.Option(
        ["rf-01=0.3,0.3", "rf-02=7.7,0.3", "rf-03=7.7,6.7", "rf-04=0.3,6.7"], help="id=x,y"
    ),
    phone_seat: str | None = typer.Option(
        None, help="Nhãn ghế có điện thoại giấu (bật sau giờ bắt đầu)"
    ),
    minutes: float = 8.0,
    seed: int = 0,
) -> None:
    """Sinh tệp ghi mô phỏng (trước giờ thi: chỉ thiết bị nền; sau giờ thi: thêm điện thoại tại ghế)."""
    import numpy as np
    from argus_rf.sim import RfScene, SimDevice

    cfg = EdgeSessionConfig.model_validate_json(config.read_text("utf-8"))
    rng = np.random.default_rng(seed)
    sensors = _sensor_map(sensor)
    scene = RfScene(
        sensors,
        [SimDevice(sensors[next(iter(sensors))][0] + 1.0, 0.5, company=0x0006, name="projector")],
    )
    t0 = cfg.starts_at.timestamp() - 300.0  # 5 phút nền trước giờ thi
    phone = None
    if phone_seat:
        st = next(s for s in cfg.seats if s.label == phone_seat)
        phone = SimDevice(st.x_m, st.y_m, name="phone", body_loss_db=5.0)
    with out.open("w", encoding="utf-8") as f:
        for k in range(int(minutes * 60)):
            t = t0 + k
            if phone is not None and t >= cfg.starts_at.timestamp() and phone not in scene.devices:
                scene.devices.append(phone)
            for rep in scene.reports(t, rng):
                obs = [
                    {
                        "k": o.kind,
                        "id": o.id,
                        "r": o.rssi,
                        "rm": o.rssi_max,
                        "n": o.n,
                        **({"c": o.company} if o.company is not None else {}),
                        "ra": int(o.random_addr),
                    }
                    for o in rep.obs
                ]
                line = json.dumps(
                    {
                        "v": 1,
                        "type": "rf",
                        "sensor": rep.sensor,
                        "t": rep.t_ms,
                        "salted": True,
                        "drop": 0,
                        "obs": obs,
                    }
                )
                f.write(f"{t:.3f}\t{line}\n")
    typer.echo(f"✓ Đã ghi {out} ({int(minutes * 60)} giây, {len(sensors)} cảm biến)")


@app.command("rf-replay")
def rf_replay(
    capture: Path,
    config: Path = typer.Option(..., help="EdgeSessionConfig JSON"),
    sensor: list[str] = typer.Option(
        ["rf-01=0.3,0.3", "rf-02=7.7,0.3", "rf-03=7.7,6.7", "rf-04=0.3,6.7"], help="id=x,y"
    ),
    ignore: list[str] = typer.Option([], help="Vùng bỏ qua x0,y0,x1,y1"),
    p0: float = -59.0,
    n: float = 2.2,
) -> None:
    """Phát lại tệp ghi cảm biến RF qua bộ theo dõi → danh sách sự kiện V18 (JSON)."""
    from argus_edge.rf import build_tracker, replay_capture

    cfg = EdgeSessionConfig.model_validate_json(config.read_text("utf-8"))
    ems = replay_capture(
        capture, cfg, build_tracker(cfg, _sensor_map(sensor), p0=p0, n=n, ignore=ignore)
    )
    typer.echo(
        json.dumps(
            [
                {
                    "behavior": e.behavior.value,
                    "seat": e.seat_label,
                    "confidence": e.confidence,
                    "start": e.ts_start,
                    "end": e.ts_end,
                    "features": e.features,
                }
                for e in ems
            ],
            ensure_ascii=False,
            indent=2,
        )
    )


@app.command()
def bench(
    provider: str = "auto", n: int = 30, image: Path | None = None, precision: str = "auto"
) -> None:
    """Đo độ trễ suy luận từng mô hình trên phần cứng hiện tại (precision: auto | fp32 | fp16 | int8)."""
    import cv2
    import numpy as np
    from argus_vision.runtime import active_provider

    from argus_edge.models import load_models

    s = EdgeSettings()
    m = load_models(s.models_dir, provider, facemesh=False, identity=False, precision=precision)
    loaded = cv2.imread(str(image)) if image else None
    if image and loaded is None:
        raise typer.BadParameter(f"Không đọc được ảnh: {image}")
    img = (
        np.asarray(loaded, dtype=np.uint8)
        if loaded is not None
        else (np.random.default_rng(0).random((1080, 1920, 3)) * 255).astype(np.uint8)
    )
    rows = {}
    for name, fn, arg in (
        ("pose@640", m.pose, img),
        ("detect@640", m.frame_detector, img),
        ("roi@320", m.roi_detector, img[300:700, 600:1000]),
    ):
        if fn is None:
            continue
        fn(arg)  # khởi động (biên dịch đồ thị GPU)
        ts = []
        for _ in range(n):
            t = time.perf_counter()
            fn(arg)
            ts.append((time.perf_counter() - t) * 1000)
        rows[name] = {
            "median_ms": round(statistics.median(ts), 2),
            "p95_ms": round(sorted(ts)[int(0.95 * (n - 1))], 2),
        }
    typer.echo(
        json.dumps(
            {"provider": active_provider(m.pose.session), "models": m.versions, "results": rows},
            indent=2,
        )
    )


@app.command("bench-cameras")
def bench_cameras(
    video: list[Path] = typer.Argument(
        ..., help="Một hoặc nhiều video; camera i phát video thứ i mod n"
    ),
    cameras: str = typer.Option("1,2,4,6,8", help="Các mức số camera, phân tách bằng dấu phẩy"),
    seconds: float = 30.0,
    provider: str = "auto",
    precision: str = "auto",
    fps: float = 8.0,
    budget: float = 0.9,
    allocator: bool = True,
    suspects: int = typer.Option(
        0, help="Số camera đầu được đánh dấu đang có nghi vấn (trọng số ưu tiên)"
    ),
    out: Path | None = typer.Option(None, help="Ghi kết quả JSON"),
) -> None:
    """Đo sức chứa: N camera phát lại song song qua pipeline thật (dùng khi chọn cấu hình máy Edge)."""
    from argus_vision.runtime import active_provider

    from argus_edge.capacity import run
    from argus_edge.models import load_models

    _log(False)
    s = EdgeSettings()
    models = load_models(
        s.models_dir, provider, facemesh=s.facemesh, identity=False, precision=precision
    )
    rows = []
    for n in (int(x) for x in cameras.split(",") if x.strip()):
        r = run(
            video,
            models,
            n,
            seconds=seconds,
            target_fps=fps,
            allocator=allocator,
            budget=budget,
            suspects=suspects,
            suspect_weight=s.suspect_weight,
        )
        rows.append(r)
        typer.echo(
            f"{n:>2} camera · tổng {r['total_fps']:6.2f} khung/s · thấp nhất {r['min_fps']:5.2f} · cao nhất {r['max_fps']:5.2f} · Jain {r['jain']:.3f} · khung p50 {r['cost_ms_p50']:5.1f} ms (suy luận {r['infer_ms_p50']:4.1f}) · suy luận bận {r['infer_util']:.0%} · CPU {r['cpu_util']:.0%} · tuổi khung p95 {r['age_ms_p95']:6.1f} ms"
            + (
                f" · cấp {r['allocated_fps']:.2f}{' QUÁ TẢI' if r['overloaded'] else ''}"
                if allocator
                else ""
            )
        )
    result = {
        "provider": active_provider(models.pose.session),
        "models": models.versions,
        "allocator": allocator,
        "budget": budget,
        "runs": rows,
    }
    if out:
        out.write_text(
            json.dumps(result, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n"
        )


#: Lệch giờ tối đa chấp nhận so với Core — trùng ngưỡng cảnh báo trên Console
CLOCK_TOLERANCE_S = 2.0


@app.command()
def doctor() -> None:
    """Kiểm tra mô hình, GPU, ffmpeg, kết nối Core, đồng bộ giờ."""
    import imageio_ffmpeg
    from argus_vision.runtime import available_providers

    s = EdgeSettings()
    checks: list[tuple[str, bool, str]] = []
    for f in (
        "yolo11n-pose.onnx",
        "yolo11s-roi320.onnx",
        "yolo11n.onnx",
        "face_detection_yunet_2023mar.onnx",
        "face_recognition_sface_2021dec.onnx",
        "face_landmarker.task",
    ):
        checks.append((f"mô hình {f}", (s.models_dir / f).exists(), str(s.models_dir / f)))
    prov = available_providers()
    checks.append(
        (
            "GPU (CUDA/DirectML)",
            any(p in prov for p in ("CUDAExecutionProvider", "DmlExecutionProvider")),
            ", ".join(prov),
        )
    )
    try:
        checks.append(("ffmpeg", True, imageio_ffmpeg.get_ffmpeg_exe()))
    except Exception as exc:  # pragma: no cover
        checks.append(("ffmpeg", False, str(exc)))
    key = s.load_key()
    checks.append(("đã kích hoạt", bool(key), str(s.key_file)))
    if key:
        from argus_edge.client import CoreClient, CoreRejected, CoreUnavailable

        try:
            from argus_edge import pki

            left = pki.expires_in_days(s.data_dir)
            checks.append(
                (
                    "chứng chỉ mTLS",
                    left is None or left > 0,
                    "chưa có (Core chạy mTLS=off)" if left is None else f"còn {left:.0f} ngày",
                )
            )
            core = CoreClient(
                s.core_url, key, verify=s.tls_verify(), cert=pki.client_cert(s.data_dir)
            )
            who = core.whoami()
            checks.append(("kết nối Core", True, f"{s.core_url} · edge {who.get('name')}"))
            off = core.clock_offset()
            checks.append(
                (
                    "đồng bộ giờ (NTP)",
                    abs(off) <= CLOCK_TOLERANCE_S,
                    f"lệch {off:+.1f} s so với Core (cho phép ±{CLOCK_TOLERANCE_S:.0f} s)",
                )
            )
        except (CoreUnavailable, CoreRejected) as exc:
            checks.append(("kết nối Core", False, str(exc)))
    for name, ok, info in checks:
        typer.echo(f"{'✓' if ok else '✗'} {name:<40} {info}")
    raise typer.Exit(
        0
        if all(ok for name, ok, _ in checks if not name.startswith("mô hình face_landmarker"))
        else 1
    )


if __name__ == "__main__":
    app()
