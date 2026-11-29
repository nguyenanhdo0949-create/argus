import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from argus_ml.agreement import agreement, cohen_kappa
from argus_ml.calibration import (
    choose_threshold,
    ece,
    fit_isotonic,
    fit_platt,
    fusion_weights,
    threshold_curve,
)
from argus_ml.evaluate import load_predictions, match_video, slice_recall, summarize, wilson
from argus_ml.labels import GroundTruth, GtEvent, IgnoreRegion, import_csv, import_label_studio

T0 = 1_800_000_000.0


def gt(
    events: list[GtEvent],
    duration: float = 600.0,
    ignore: list[IgnoreRegion] | None = None,
    video: str = "v.mp4",
) -> GroundTruth:
    subjects = [
        {"id": "S1", "seat": "A1", "attributes": {"glasses": True}},
        {"id": "S2", "seat": "A2", "attributes": {"glasses": False}},
    ]
    return GroundTruth(
        video=video, duration_s=duration, subjects=subjects, events=events, ignore=ignore or []
    )


def write_preds(path: Path, eps: list[dict]) -> None:
    lines = []
    for k, e in enumerate(eps):
        start = datetime.fromtimestamp(T0 + e["start"], UTC)
        end = datetime.fromtimestamp(T0 + e["end"], UTC)
        feats = {"episode": f"ep{k}", "emitted_at_s": e.get("alert", e["start"] + 1)}
        base = {
            "event_id": f"id{k}a",
            "behavior": e["b"],
            "seat_label": e.get("seat"),
            "confidence": e.get("score", 0.9),
            "p_candidate": 0.5,
            "features": feats,
        }
        lines.append(
            json.dumps({**base, "state": "ACTIVE", "ts_start": start.isoformat(), "ts_end": None})
        )
        lines.append(
            json.dumps(
                {
                    **base,
                    "event_id": f"id{k}b",
                    "state": "ENDED",
                    "ts_start": start.isoformat(),
                    "ts_end": end.isoformat(),
                }
            )
        )
    path.write_text("\n".join(lines) + "\n", "utf-8")


def test_normalize_merges_close_labels_and_drops_tiny() -> None:
    g = gt(
        [
            GtEvent("V04_PHONE_USE", 10, 12, "A1"),
            GtEvent("V04_PHONE_USE", 13, 15, "A1"),
            GtEvent("V04_PHONE_USE", 20, 20.2, "A1"),
        ]
    )
    n = g.normalized()
    assert [(e.t_start, e.t_end) for e in n.events] == [(10, 15)]


def test_validate_rejects_bad_labels() -> None:
    with pytest.raises(ValueError):
        gt([GtEvent("V99_NOPE", 1, 2)]).validate()
    with pytest.raises(ValueError):
        gt([GtEvent("V16_CAMERA_TAMPER", 1, 2, seat="A1")]).validate()
    with pytest.raises(ValueError):
        gt([GtEvent("V04_PHONE_USE", 5, 2, "A1")]).validate()


def test_kappa_matches_textbook_example() -> None:
    # Ví dụ kinh điển: 50 mục, đồng ý 35 (20 có + 15 không) ⇒ p_o = 0.7, p_e = 0.5 ⇒ κ = 0.4
    a = np.array([1] * 25 + [0] * 25)
    b = np.array([1] * 20 + [0] * 5 + [1] * 10 + [0] * 15)
    assert cohen_kappa(a, b) == pytest.approx(0.4)
    assert cohen_kappa(a, a) == pytest.approx(1.0)


def test_agreement_between_annotators() -> None:
    a = gt(
        [GtEvent("V04_PHONE_USE", 10, 20, "A1"), GtEvent("V08_LOOKING_AT_NEIGHBOR", 100, 104, "A2")]
    )
    b = gt(
        [GtEvent("V04_PHONE_USE", 11, 20, "A1"), GtEvent("V08_LOOKING_AT_NEIGHBOR", 300, 303, "A2")]
    )
    res = agreement(a, b)
    assert res["V04_PHONE_USE"]["kappa"] > 0.9 and res["V04_PHONE_USE"]["event_f1"] == 1.0
    assert (
        res["V08_LOOKING_AT_NEIGHBOR"]["kappa"] < 0.1
        and res["V08_LOOKING_AT_NEIGHBOR"]["event_f1"] == 0.0
    )


def test_imports(tmp_path: Path) -> None:
    csv_path = tmp_path / "labels.csv"
    csv_path.write_text(
        "video,behavior,seat,start_s,end_s\nv1.mp4,V04_PHONE_USE,B4,10,15\nv1.mp4,V16_CAMERA_TAMPER,,30,40\n",
        "utf-8",
    )
    g = import_csv(csv_path)["v1.mp4"]
    assert len(g.events) == 2 and g.events[1].seat is None
    ls = [
        {
            "data": {"video": "/data/upload/1/v2.mp4"},
            "annotations": [
                {
                    "completed_by": 3,
                    "result": [
                        {
                            "id": "r1",
                            "type": "timelinelabels",
                            "value": {
                                "ranges": [{"start": 26, "end": 75}],
                                "timelinelabels": ["V04_PHONE_USE"],
                            },
                        },
                        {"id": "r1", "type": "textarea", "value": {"text": ["b4"]}},
                        {
                            "id": "r2",
                            "type": "timelinelabels",
                            "value": {
                                "ranges": [{"start": 101, "end": 150}],
                                "timelinelabels": ["IGNORE"],
                            },
                        },
                    ],
                }
            ],
        }
    ]
    p = tmp_path / "ls.json"
    p.write_text(json.dumps(ls), "utf-8")
    g2 = import_label_studio(p, fps=25)["v2.mp4"]
    assert (
        g2.events[0].seat == "B4"
        and g2.events[0].t_start == pytest.approx(1.0)
        and g2.events[0].t_end == pytest.approx(3.0)
    )
    assert len(g2.ignore) == 1


def test_matching_counts_tp_fp_fn_dup_and_ignore(tmp_path: Path) -> None:
    g = gt(
        [
            GtEvent("V04_PHONE_USE", 100, 110, "A1"),
            GtEvent("V04_PHONE_USE", 300, 305, "A2"),
            GtEvent("V16_CAMERA_TAMPER", 400, 420),
        ],
        ignore=[IgnoreRegion(500, 520, "che")],
    )
    preds = tmp_path / "p.jsonl"
    write_preds(
        preds,
        [
            {
                "b": "V04_PHONE_USE",
                "seat": "A1",
                "start": 101,
                "end": 112,
                "alert": 102.5,
            },  # TP, trễ 2.5 s
            {"b": "V04_PHONE_USE", "seat": "A1", "start": 104, "end": 108},  # trùng
            {"b": "V04_PHONE_USE", "seat": "A2", "start": 200, "end": 204},  # sai (FP)
            {"b": "V16_CAMERA_TAMPER", "start": 401, "end": 425},  # TP cấp phòng
            {"b": "V04_PHONE_USE", "seat": "A1", "start": 505, "end": 510},  # trong vùng IGNORE
        ],
    )
    r = match_video(g, load_predictions(preds, T0))
    assert (
        r.tp["V04_PHONE_USE"],
        r.fp["V04_PHONE_USE"],
        r.fn["V04_PHONE_USE"],
        r.dup["V04_PHONE_USE"],
    ) == (1, 1, 1, 1)
    assert r.tp["V16_CAMERA_TAMPER"] == 1 and r.latency["V04_PHONE_USE"] == [pytest.approx(2.5)]
    s = summarize([r], boot=50)
    assert (
        s["behaviors"]["V04_PHONE_USE"]["precision"] == 0.5
        and s["behaviors"]["V04_PHONE_USE"]["recall"] == 0.5
    )
    assert s["behaviors"]["ALL"]["tp"] == 2
    sl = slice_recall([r], {"v.mp4": g}, "glasses")
    assert sl["True"]["recall"] == 1.0 and sl["False"]["recall"] == 0.0


def test_bootstrap_ci_contains_point_estimate(tmp_path: Path) -> None:
    rng = np.random.default_rng(1)
    results = []
    for v in range(12):
        events = [GtEvent("V02_ABSENCE", 50 * k + 10, 50 * k + 30, "A1") for k in range(5)]
        g = gt(events, duration=300, video=f"v{v}.mp4")
        eps = [
            {"b": "V02_ABSENCE", "seat": "A1", "start": e.t_start + 1, "end": e.t_end}
            for e in events
            if rng.random() < 0.8
        ]
        p = tmp_path / f"p{v}.jsonl"
        write_preds(p, eps or [{"b": "V02_ABSENCE", "seat": "A2", "start": 1, "end": 3}])
        results.append(match_video(g, load_predictions(p, T0)))
    s = summarize(results, boot=400)["behaviors"]["V02_ABSENCE"]
    lo, hi = s["ci95"]["recall"]
    assert lo <= s["recall"] <= hi and 0.5 < s["recall"] < 0.95


def test_wilson_interval() -> None:
    lo, hi = wilson(90, 100)
    assert lo == pytest.approx(0.8256, abs=1e-3) and hi == pytest.approx(0.9448, abs=1e-3)


def test_calibration_tools_recover_known_relationships() -> None:
    rng = np.random.default_rng(5)
    s = rng.random(4000)
    y = rng.random(4000) < s**2  # điểm thô bị "quá tự tin" so với xác suất thật s²
    raw_ece, _ = ece(s, y)
    iso = fit_isotonic(s, y)
    cal_ece, _ = ece(iso.predict(s), y)
    assert cal_ece < raw_ece / 3
    platt = fit_platt(s, y)
    assert platt.a > 0
    # Hồi quy logistic khôi phục hướng của LLR: hành vi 0 là chứng cứ mạnh, hành vi 1 là nhiễu
    n = 3000
    cheat = rng.random(n) < 0.1
    counts = np.c_[rng.poisson(np.where(cheat, 2.0, 0.05)), rng.poisson(0.5, n)]
    fw = fusion_weights(counts, cheat, ["V04", "V08"], boot=50)
    assert fw["log_lr"]["V04"] > 2.0 and abs(fw["log_lr"]["V08"]) < 0.5


def test_threshold_selection_respects_faph_budget() -> None:
    scored = [
        (0.95, True),
        (0.9, True),
        (0.85, False),
        (0.8, True),
        (0.7, False),
        (0.6, False),
        (0.55, True),
    ]
    curve = threshold_curve(scored, n_positive=5, hours=2.0)
    best = choose_threshold(curve, faph_budget=0.5)
    assert (
        best is not None
        and best["threshold"] == 0.8
        and best["recall"] == 0.6
        and best["faph"] == 0.5
    )
    assert choose_threshold(curve, faph_budget=-1) is None


def test_predictions_without_end_and_alert(tmp_path: Path) -> None:
    p = tmp_path / "p.jsonl"
    start = datetime.fromtimestamp(T0 + 10, UTC).isoformat()
    p.write_text(
        json.dumps(
            {
                "event_id": "x",
                "behavior": "V16_CAMERA_TAMPER",
                "state": "ACTIVE",
                "ts_start": start,
                "ts_end": None,
                "confidence": 0.8,
                "features": {},
            }
        )
        + "\n",
        "utf-8",
    )
    ep = load_predictions(p, T0)[0]
    assert ep.start == pytest.approx(10) and ep.alert_at == pytest.approx(10) and ep.seat is None
