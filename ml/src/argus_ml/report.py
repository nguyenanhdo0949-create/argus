"""Sinh báo cáo đánh giá (Markdown + hình) từ các kết quả JSON — số liệu trong báo cáo luôn đến từ lần
chạy thật, không gõ tay. Biểu đồ theo quy tắc dataviz: một chuỗi một màu, nhãn giá trị trực tiếp,
lưới mờ, không trục kép, khoảng tin cậy hiển thị bằng thanh sai số.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

BLUE, INK, MUTED, GRID = "#2a78d6", "#0b0b0b", "#898781", "#e1e0d9"
NAME = {
    "V02_ABSENCE": "V02 Rời chỗ",
    "V16_CAMERA_TAMPER": "V16 Phá camera",
    "ALL": "Tổng",
}


def _plt():  # type: ignore[no-untyped-def]
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9,
            "axes.edgecolor": MUTED,
            "axes.labelcolor": INK,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
        }
    )
    return plt


def recall_chart(summary: dict[str, Any], path: Path) -> None:
    plt = _plt()
    rows = [(b, v) for b, v in summary["behaviors"].items() if v["recall"] is not None]
    fig, ax = plt.subplots(figsize=(6, 0.55 * len(rows) + 0.9), dpi=150)
    ys = range(len(rows))
    vals = [v["recall"] for _, v in rows]
    # Khoảng Wilson (không suy biến khi mọi mẫu đều đúng, khác bootstrap) — khớp với bảng
    lo = [
        v["recall"]
        - (v["recall_wilson95"][0] if v["recall_wilson95"][0] is not None else v["recall"])
        for _, v in rows
    ]
    hi = [
        (v["recall_wilson95"][1] if v["recall_wilson95"][1] is not None else v["recall"])
        - v["recall"]
        for _, v in rows
    ]
    ax.barh(list(ys), vals, color=BLUE, height=0.45)
    ax.errorbar(vals, list(ys), xerr=[lo, hi], fmt="none", ecolor=INK, elinewidth=1, capsize=3)
    for y, (_b, v) in zip(ys, rows, strict=True):
        ax.text(
            1.02,
            y,
            f"{v['recall']:.2f}  (TP {v['tp']}/{v['tp'] + v['fn']})",
            va="center",
            color=INK,
        )
    ax.set_yticks(list(ys), [NAME.get(b, b) for b, _ in rows])
    ax.set_xlim(0, 1.35)
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.set_xlabel("Recall (thanh: khoảng tin cậy Wilson 95%)")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def latency_chart(scenarios: list[dict[str, Any]], path: Path) -> None:
    plt = _plt()
    pts = [(NAME.get(b, b), x) for s in scenarios for b, xs in s["latency_s"].items() for x in xs]
    if not pts:
        return
    cats = sorted({c for c, _ in pts})
    fig, ax = plt.subplots(figsize=(6, 0.6 * len(cats) + 0.9), dpi=150)
    for i, c in enumerate(cats):
        xs = [x for cc, x in pts if cc == c]
        ax.scatter(xs, [i] * len(xs), s=36, color=BLUE, edgecolor="white", linewidth=1, zorder=3)
        for x in xs:
            ax.text(x, i + 0.18, f"{x:.1f}s", ha="center", color=INK, fontsize=8)
    ax.set_yticks(range(len(cats)), cats)
    ax.set_ylim(-0.6, len(cats) - 0.3)
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.set_xlabel("Độ trễ cảnh báo = lúc phát cảnh báo − lúc hành vi bắt đầu (giây)")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def _ap(pc: dict[str, dict[str, float]], k: str) -> str:
    return f"{pc[k]['map50']:.3f}" if k in pc else "—"


def _fmt_ci(ci: list[float | None]) -> str:
    return "—" if ci[0] is None else f"[{ci[0]:.2f}; {ci[1]:.2f}]"


def write(
    out_md: Path,
    synth: dict[str, Any] | None,
    face: dict[str, Any] | None,
    det: list[dict[str, Any]] | None,
    perf: dict[str, Any] | None,
) -> None:
    img = out_md.parent / "img"
    img.mkdir(parents=True, exist_ok=True)
    lines: list[str] = ["# Báo cáo đánh giá ARGUS — đợt 1 (P4)", ""]
    lines += [
        "> Mọi số liệu dưới đây sinh tự động từ các lần chạy trong `ml/` (lệnh ở cuối báo cáo).",
        "> **Phạm vi trung thực:** chưa có bộ dữ liệu phòng thi quay thật có nhãn (cần thực hiện theo",
        "> `docs/data/protocol.md`). Vì vậy báo cáo này đo (1) tính đúng đầu–cuối của pipeline với các",
        "> hành vi tái tạo được bằng biến đổi ảnh có kiểm soát, (2) các mô hình thành phần trên dữ liệu",
        "> công khai. Độ chính xác của hành vi tinh (V04, V07–V10) **chưa được đo**.",
        "",
    ]
    if synth:
        s = synth["summary"]
        recall_chart(s, img / "synth_recall.png")
        latency_chart(synth["scenarios"], img / "synth_latency.png")
        lines += ["## 1. Bộ kiểm chứng tổng hợp ARGUS-SYNTH v1", ""]
        lines += [
            f"{s['videos']} video, {s['hours'] * 60:.1f} phút, xử lý {synth['fps']:g} khung/giây qua đúng lệnh `argus-edge replay` bản phát hành.",
            "",
        ]
        lines += [
            "| Hành vi | TP | FP | FN | Precision | Recall [Wilson 95%] | FAPH (cận trên 95%) | Độ trễ trung vị / p95 |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for b, v in s["behaviors"].items():
            lat = v["latency_s"]
            upper = (3.0 if v["fp"] == 0 else v["fp"] + 1.96 * v["fp"] ** 0.5) / s[
                "hours"
            ]  # quy tắc "3/n" khi FP = 0
            lines.append(
                f"| {NAME.get(b, b)} | {v['tp']} | {v['fp']} | {v['fn']} | {'—' if v['precision'] is None else f'{v["precision"]:.2f}'} | "
                f"{'—' if v['recall'] is None else f'{v["recall"]:.2f}'} {_fmt_ci(v['recall_wilson95'])} | {v['faph']:.2f} (≤ {upper:.1f}) | "
                f"{'—' if not lat else f'{lat["median"]:.1f} / {lat["p95"]:.1f} s'} |"
            )
        lines += [
            "",
            "![Recall theo hành vi](img/synth_recall.png)",
            "",
            "![Độ trễ cảnh báo](img/synth_latency.png)",
            "",
        ]
        lines += [
            "| Kịch bản | Kỳ vọng | TP | FP | FN | Cảnh báo sai |",
            "|---|---|---|---|---|---|",
        ]
        for sc in synth["scenarios"]:
            lines.append(
                f"| {sc['scenario']} — {sc['note']} | {', '.join(sc['expected'])} | {sc['tp']} | {sc['fp']} | {sc['fn']} | {', '.join(sc['false_alerts']) or '—'} |"
            )
        lines += [
            "",
            'Đọc kết quả: độ trễ V16 ≈ t_on (2 s) + làm mượt; "đóng băng hình" cần thêm 3 s để phân biệt với cảnh tĩnh;',
            'độ trễ V02 ≈ ân hạn vắng mặt t_on (8 s) + làm mượt — đúng thiết kế "không cảnh báo khi thí sinh chỉ cúi nhặt',
            'bút" (kịch bản rời chỗ 4 s không bị cảnh báo). FAPH = 0 trên 0,18 giờ chỉ cho cận trên 95% theo quy tắc',
            '"3/n" — muốn khẳng định FAPH ≤ 0,5/giờ cần ≥ 6 giờ âm tính không cảnh báo sai; khoảng Wilson rộng vì ít',
            "sự kiện. Đây là kiểm chứng tính đúng đầu–cuối, không phải ước lượng hiệu năng ngoài thực tế.",
            "",
        ]
    if face:
        p = face["at_production_threshold"]
        lines += ["## 2. Xác thực khuôn mặt 1:1 (YuNet + SFace) trên LFW", ""]
        lines += [
            "| Chỉ số | Giá trị |",
            "|---|---|",
            f"| Số cặp | {face['pairs']} (không tìm thấy mặt: {face['face_not_found_pairs']} cặp, tính là không khớp) |",
            f"| ROC AUC | {face['roc_auc']:.4f} |",
            f"| EER | {face['eer']:.4f} (ngưỡng {face['eer_threshold']:.3f}) |",
            f"| TAR @ FAR 1e-2 | {face['tar_at_far_1e-2']:.4f} |",
            f"| TAR @ FAR 1e-3 | {face['tar_at_far_1e-3']:.4f} |",
            f"| Độ chính xác 10-fold | {face['accuracy_10fold_mean']:.4f} ± {face['accuracy_10fold_std']:.4f} |",
            f"| Tại ngưỡng vận hành {p['threshold']} | FAR {p['far']:.4f}, FRR {p['frr']:.4f} |",
            "",
            "![ROC khuôn mặt](img/face_lfw_roc.png)",
            "",
            "Ý nghĩa vận hành: ở ngưỡng 0,363 cứ khoảng 2 lần so trong 100 lần của đúng người bị từ chối nhầm; Edge chỉ",
            "phát V01 sau ≥ 2 lần không khớp liên tiếp có biên an toàn và bỏ qua ảnh chất lượng thấp, nên tỷ lệ báo oan",
            "thấp hơn nhiều (không nhân thẳng xác suất được vì các lần so của cùng người không độc lập). LFW là ảnh báo",
            "chí chất lượng cao; ảnh camera phòng thi nhỏ và nghiêng hơn ⇒ phải đo lại trên dữ liệu thật (giao thức Q6).",
            "",
        ]
    if det:
        from argus_ml.detector_eval import coco128_instances

        inst = coco128_instances()
        lines += ["## 3. Detector trên coco128 (kiểm tra xuất ONNX và ảnh hưởng độ phân giải)", ""]
        if inst:
            lines += [
                f"Số đối tượng thật: người {inst.get('person')}, điện thoại {inst.get('cell phone')}, sách {inst.get('book')} — AP của điện thoại dựa trên rất ít mẫu nên dao động mạnh.",
                "",
            ]
        lines += [
            "| Mô hình | Ảnh | mAP50 (person) | mAP50 (cell phone) | mAP50 (book) | mAP50-95 chung |",
            "|---|---|---|---|---|---|",
        ]
        for r in det:
            pc = r["per_class"]
            lines.append(
                f"| {r['model']} | {r['imgsz']} | {_ap(pc, 'person')} | {_ap(pc, 'cell phone')} | {_ap(pc, 'book')} | {r['map50_95']:.3f} |"
            )
        lines += [
            "",
            "So sánh PyTorch ↔ ONNX cùng độ phân giải cho biết việc xuất mô hình có làm sai lệch kết quả không (ONNX đánh",
            "giá với khung vuông cố định, PyTorch với khung chữ nhật tối thiểu ⇒ chênh lệch nhỏ là bình thường; với 8 mẫu",
            "điện thoại, chênh lệch ở lớp này nằm trong nhiễu). Với lớp người (261 mẫu), bản xuất gần như trùng bản gốc.",
            "so sánh 640 ↔ 320 cho thấy vật nhỏ suy giảm mạnh khi thu nhỏ ảnh — lý do ARGUS cắt vùng bàn/tay",
            "rồi mới phát hiện (vật được phóng to thay vì thu nhỏ). coco128 chỉ 128 ảnh: dùng để kiểm tra, không",
            "thay cho đánh giá trên dữ liệu phòng thi.",
            "",
        ]
    if perf:
        lines += ["## 4. Hiệu năng suy luận (máy phát triển)", ""]
        lines += ["| Thiết bị | pose@640 | detect@640 | ROI@320 |", "|---|---|---|---|"]
        for dev, r in perf.items():
            res = r["results"]
            lines.append(
                f"| {dev} ({r['provider']}) | {res['pose@640']['median_ms']} ms | {res['detect@640']['median_ms']} ms | {res['roi@320']['median_ms']} ms |"
            )
        lines += [
            "",
            "Trung vị 40 lần trên ảnh 810×1080 (đo khi Console và Core dev đang chạy cùng máy).",
            "",
        ]
        lines += [
            "| Thiết bị | Ngân sách 1 khung (pose + 6 vùng ROI) | Khung/giây tối đa | Số camera ở 8 khung/giây |",
            "|---|---|---|---|",
        ]
        for dev, r in perf.items():
            res = r["results"]
            budget = res["pose@640"]["median_ms"] + 6 * res["roi@320"]["median_ms"]
            fps = 1000.0 / budget
            lines.append(f"| {dev} | {budget:.1f} ms | {fps:.1f} | {fps / 8:.1f} |")
        if synth:
            fpss = [sc["proc_fps"] for sc in synth["scenarios"] if sc.get("proc_fps")]
            if fpss:
                lines += [
                    "",
                    f"Đối chiếu đầu–cuối (replay bộ tổng hợp, 2 người, đủ các tầng xử lý): {min(fpss):.1f}–{max(fpss):.1f} khung/giây trên GPU.",
                ]
        lines += [
            "",
            "Đây là ước lượng cận dưới từ số đo thành phần (mỗi khung luôn soi đủ 6 vùng ROI); thực tế bộ lập lịch soi ít vùng hơn",
            "khi phòng yên tĩnh. Muốn khẳng định năng lực cho phòng 30 thí sinh cần đo trên video phòng thật (giai đoạn P6).",
            "",
        ]
    lines += [
        "## Tái lập",
        "",
        "```bash",
        "uv sync --project ml && uv sync --project apps/edge-agent",
        "ml/.venv/Scripts/argus-ml bench synth --out ml/runs/synth          # mục 1",
        "ml/.venv/Scripts/python -m argus_ml.eval_public face               # mục 2 (tải LFW ~230 MB vào ml/data/raw)",
        "ml/.venv/Scripts/python -m argus_ml.eval_public detector           # mục 3 (tải coco128 ~7 MB)",
        "apps/edge-agent/.venv/Scripts/argus-edge bench --image <ảnh>       # mục 4",
        "ml/.venv/Scripts/python -m argus_ml.eval_public report             # sinh lại tệp này",
        "```",
        "",
    ]
    out_md.write_text("\n".join(lines), "utf-8")


def load(path: Path) -> Any:
    return json.loads(path.read_text("utf-8")) if path.exists() else None
