"""Đánh giá tái lập mô-đun vô tuyến (P5.5) bằng mô phỏng — chưa có phép đo phòng thi thật.

1. Định vị: phòng 8×7 m, 30 ghế; điện thoại tại ghế ngẫu nhiên (suy hao cơ thể/túi 0–10 dB), cảm biến
   ở góc/tường; che khuất tĩnh theo liên kết σ_link ∈ {2, 3, 5} dB + fading nhanh 4 dB/gói. So sánh
   3/4/6 cảm biến, có/không ước lượng công suất chưa biết. Sai số sau 60 s Kalman; tỉ lệ ghế thật là
   ghế gần nhất (top-1) và nằm trong 3 ghế gần nhất (top-3).
2. Phát hiện: độ trễ từ lúc điện thoại xuất hiện đến sự kiện V18 đầu tiên; cảnh báo sai trong phòng chỉ
   có thiết bị nền (máy chiếu, máy tính giám thị) suốt 60 phút mô phỏng.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
from argus_rf import Kalman2D, PathLoss, RfTracker, locate
from argus_rf.sim import RfScene, SimDevice

ROOT = Path(__file__).resolve().parents[3]
SEATS = [
    (f"{chr(65 + r)}{c + 1}", 1.0 + 1.2 * c, 1.5 + 1.1 * r) for r in range(5) for c in range(6)
]
BOUNDS = (0.0, 0.0, 8.0, 7.0)
LAYOUTS = {
    3: {"rf-01": (0.3, 0.3), "rf-02": (7.7, 0.3), "rf-03": (4.0, 6.7)},
    4: {"rf-01": (0.3, 0.3), "rf-02": (7.7, 0.3), "rf-03": (7.7, 6.7), "rf-04": (0.3, 6.7)},
    6: {
        "rf-01": (0.3, 0.3),
        "rf-02": (7.7, 0.3),
        "rf-03": (7.7, 6.7),
        "rf-04": (0.3, 6.7),
        "rf-05": (0.3, 3.5),
        "rf-06": (7.7, 3.5),
    },
}


def _trial(
    sensors: dict[str, tuple[float, float]],
    sigma_link: float,
    unknown_power: bool,
    rng: np.random.Generator,
) -> tuple[float, bool, bool]:
    seat = SEATS[rng.integers(len(SEATS))]
    dev = SimDevice(
        seat[1] + rng.normal(0, 0.15),
        seat[2] + rng.normal(0, 0.15),
        name=str(rng.integers(1 << 30)),
        body_loss_db=float(rng.uniform(0, 10)),
    )
    scene = RfScene(sensors, [dev], sigma_link_db=sigma_link)
    model, ema, kf = PathLoss(), {}, None
    for t in range(60):
        for rep in scene.reports(float(t), rng):
            for o in rep.obs:
                ema[rep.sensor] = (
                    o.rssi if rep.sensor not in ema else 0.7 * ema[rep.sensor] + 0.3 * o.rssi
                )
        fix = locate(sensors, ema, model, BOUNDS, unknown_power=unknown_power)
        if fix is None:
            continue
        if kf is None:
            kf = Kalman2D(fix.x, fix.y, fix.cov)
            kf.t = float(t)
        else:
            kf.update(fix, float(t))
    if kf is None:
        return float("nan"), False, False
    err = float(np.hypot(kf.x[0] - dev.x, kf.x[1] - dev.y))
    near = sorted(SEATS, key=lambda s: np.hypot(s[1] - kf.x[0], s[2] - kf.x[1]))
    return err, near[0][0] == seat[0], seat[0] in [s[0] for s in near[:3]]


def localization(rng: np.random.Generator, n: int = 40) -> list[dict[str, Any]]:
    rows = []
    for n_sensors, sensors in LAYOUTS.items():
        for sigma in (2.0, 3.0, 5.0):
            for unknown in (True, False):
                if unknown and n_sensors < 4:
                    continue
                res = [_trial(sensors, sigma, unknown, rng) for _ in range(n)]
                errs = np.array([r[0] for r in res])
                rows.append(
                    {
                        "sensors": n_sensors,
                        "sigma_link_db": sigma,
                        "unknown_power": unknown,
                        "median_err_m": round(float(np.nanmedian(errs)), 2),
                        "p90_err_m": round(float(np.nanpercentile(errs, 90)), 2),
                        "seat_top1": round(float(np.mean([r[1] for r in res])), 3),
                        "seat_top3": round(float(np.mean([r[2] for r in res])), 3),
                        "n": n,
                    }
                )
    return rows


def detection(rng: np.random.Generator, n: int = 20) -> dict[str, Any]:
    sensors = LAYOUTS[4]
    latencies, flagged_near = [], []
    for _ in range(n):
        tr = RfTracker(sensors, PathLoss(), SEATS, bounds=BOUNDS)
        scene = RfScene(
            sensors,
            [
                SimDevice(4.0, 0.5, company=0x0006, name="pc"),
                SimDevice(1.0, 0.5, company=0x0006, name="proctor"),
            ],
        )
        for t in range(0, 180):  # 3 phút nền
            tr.set_baseline_phase(True, float(t))
            for rep in scene.reports(float(t), rng):
                tr.ingest(rep, float(t))
        tr.set_baseline_phase(False, 180.0)
        seat = SEATS[rng.integers(len(SEATS))]
        scene.devices.append(
            SimDevice(
                seat[1],
                seat[2],
                name=f"phone{rng.integers(1 << 30)}",
                body_loss_db=float(rng.uniform(0, 10)),
            )
        )
        first = None
        for t in range(180, 480):
            for rep in scene.reports(float(t), rng):
                tr.ingest(rep, float(t))
            found = [f for f in tr.step(float(t)) if f.kind == "device"]
            if found and first is None:
                first = found[0]
                latencies.append(t - 180)
                flagged_near.append(seat[0] in [s for s, _ in first.candidates])
                break
    # Cảnh báo sai: 60 phút chỉ có thiết bị nền
    tr = RfTracker(sensors, PathLoss(), SEATS, bounds=BOUNDS)
    scene = RfScene(
        sensors,
        [
            SimDevice(4.0, 0.5, company=0x0006, name="pc"),
            SimDevice(1.0, 0.5, company=0x0006, name="proctor"),
        ],
    )
    fa = 0
    for t in range(0, 3600 + 180):
        tr.set_baseline_phase(t < 180, float(t))
        for rep in scene.reports(float(t), rng):
            tr.ingest(rep, float(t))
        fa += len(tr.step(float(t)))
    return {
        "trials": n,
        "detected": len(latencies),
        "median_latency_s": float(np.median(latencies)) if latencies else None,
        "max_latency_s": float(np.max(latencies)) if latencies else None,
        "true_seat_in_top3": round(float(np.mean(flagged_near)), 3) if flagged_near else None,
        "false_alarms_60min_baseline_only": fa,
    }


def write_md(res: dict[str, Any], path: Path) -> None:
    rows = "\n".join(
        f"| {r['sensors']} | {r['sigma_link_db']:g} | {'có' if r['unknown_power'] else 'không'} | {r['median_err_m']:.2f} | {r['p90_err_m']:.2f} | {100 * r['seat_top1']:.0f}% | {100 * r['seat_top3']:.0f}% |"
        for r in res["localization"]
    )
    d = res["detection"]
    loc = {(r["sensors"], r["sigma_link_db"], r["unknown_power"]): r for r in res["localization"]}
    typ = loc[(4, 3.0, True)]
    hard = loc[(4, 5.0, True)]
    up4 = (loc[(4, 3.0, False)]["median_err_m"], loc[(4, 3.0, True)]["median_err_m"])
    up6 = (loc[(6, 3.0, False)]["median_err_m"], loc[(6, 3.0, True)]["median_err_m"])
    best = loc[(6, 2.0, True)]
    text = f"""# Đánh giá mô-đun vô tuyến (P5.5)

> Sinh tự động bởi `argus-ml bench rf` lúc {res["generated_at"]} (seed {res["seed"]}, {res["elapsed_s"]:.0f} s). Dữ liệu
> **mô phỏng** theo mô hình suy hao log-khoảng cách + che khuất log-chuẩn — chưa có phép đo trong phòng thi
> thật. Firmware cảm biến (apps/rf-sensor) chưa được biên dịch/nạp trên phần cứng trong môi trường này.

## 1. Định vị điện thoại bằng RSSI (60 s, Kalman)

Phòng 8×7 m, lưới 30 ghế 1,2 × 1,1 m; điện thoại tại ghế ngẫu nhiên, suy hao cơ thể/túi 0–10 dB (chưa
biết); P0 = −59 dBm, n = 2,2; fading nhanh 4 dB/gói; {res["localization"][0]["n"]} lượt mỗi cấu hình.

| Cảm biến | σ che khuất (dB) | Ước lượng công suất chưa biết | Sai số trung vị (m) | p90 (m) | Đúng ghế (top-1) | Ghế thật trong 3 ghế gần nhất |
|---:|---:|---|---:|---:|---:|---:|
{rows}

**Đọc kết quả.** RSSI trong nhà chỉ khoanh được **vùng**, không chỉ đích danh ghế. Cấu hình điển hình (4
cảm biến góc phòng, che khuất 3 dB): sai số trung vị {typ["median_err_m"]:.2f} m, ghế thật là ghế gần nhất
{100 * typ["seat_top1"]:.0f}% số lần và nằm trong 3 ghế gần nhất {100 * typ["seat_top3"]:.0f}%. Che khuất mạnh (5 dB — phòng đông,
nhiều vật chắn) giảm còn {100 * hard["seat_top3"]:.0f}%. Ước lượng thêm công suất chưa biết (cần ≥ 4 cảm biến) giảm sai số trung vị
{up4[0]:.2f} → {up4[1]:.2f} m (4 cảm biến) và {up6[0]:.2f} → {up6[1]:.2f} m (6 cảm biến) ở che khuất 3 dB; lợi ích mất dần
khi che khuất lớn. Tốt nhất đo được: 6 cảm biến, 2 dB — {best["median_err_m"]:.2f} m, top-3 {100 * best["seat_top3"]:.0f}%.
Che khuất tĩnh không giảm theo thời gian (Kalman chỉ khử dao động nhanh) ⇒ Edge cộng sai số nền 1 m
vào độ bất định và báo **danh sách ghế lân cận** cho giám thị xác minh, không kết luận một ghế cụ thể.

## 2. Phát hiện thiết bị bật sau giờ thi (4 cảm biến)

| Chỉ số | Giá trị |
|---|---:|
| Số lượt thử / phát hiện được | {d["trials"]} / {d["detected"]} |
| Độ trễ trung vị / tối đa (s) | {d["median_latency_s"]} / {d["max_latency_s"]} |
| Ghế thật nằm trong 3 ghế được báo | {d["true_seat_in_top3"]} |
| Cảnh báo sai trong 60 phút chỉ có thiết bị nền | {d["false_alarms_60min_baseline_only"]} |

Độ trễ ≈ ngưỡng bền vững 60 s (cố ý: thiết bị đi ngang qua hành lang hay điện thoại giám thị bật thoáng
qua không gây cảnh báo). Ở lần báo đầu tiên (mới 60 s dữ liệu), ghế thật nằm trong 3 ghế được báo
{100 * (d["true_seat_in_top3"] or 0):.0f}% số lần — tức cảnh báo đúng PHÒNG gần như chắc chắn, còn vùng ghế chỉ là gợi ý để giám thị đi
kiểm tra; vị trí tốt dần khi thiết bị tiếp tục phát. Không phát hiện được điện thoại tắt nguồn/chế độ máy bay; điện thoại đổi MAC
ngẫu nhiên liên tục được bắt bởi cơ chế "tăng đột biến hoạt động" so với nền (kiểm thử đơn vị).

## Tái lập

```powershell
ml/.venv/Scripts/argus-ml bench rf --out ml/runs/rf
```
"""
    path.write_text(text, "utf-8")


def rerender(out_dir: Path) -> None:
    """Kết xuất lại báo cáo từ JSON đã có (không chạy lại mô phỏng)."""
    write_md(
        json.loads((out_dir / "rf_eval.json").read_text("utf-8")),
        ROOT / "docs" / "evaluation" / "rf.md",
    )


def run(out_dir: Path, seed: int = 9) -> dict[str, Any]:
    t0 = time.perf_counter()
    rng = np.random.default_rng(seed)
    res: dict[str, Any] = {
        "seed": seed,
        "generated_at": time.strftime("%Y-%m-%d %H:%M"),
        "localization": localization(rng),
        "detection": detection(rng),
    }
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "rf_eval.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), "utf-8")
    write_md(res, ROOT / "docs" / "evaluation" / "rf.md")
    return res
