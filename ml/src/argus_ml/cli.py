"""Dòng lệnh ARGUS ML.

argus-ml labels import --format csv|label-studio <tệp> --out <thư mục>
argus-ml labels agreement <a.json> <b.json>
argus-ml eval <thư-mục-nhãn> <thư-mục-dự-đoán> --t0 <epoch> --out report.json
argus-ml bench synth --out ml/runs/synth
argus-ml bench audio --out ml/runs/audio
argus-ml bench rf --out ml/runs/rf
argus-ml bench watermark --out ml/runs/watermark
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from argus_ml.agreement import agreement
from argus_ml.evaluate import load_predictions, match_video, summarize
from argus_ml.labels import GroundTruth, import_csv, import_label_studio


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="argus-ml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    lab = sub.add_parser("labels")
    lsub = lab.add_subparsers(dest="action", required=True)
    imp = lsub.add_parser("import")
    imp.add_argument("--format", choices=["csv", "label-studio"], required=True)
    imp.add_argument("source", type=Path)
    imp.add_argument("--out", type=Path, required=True)
    imp.add_argument("--fps", type=float, default=25.0)
    agr = lsub.add_parser("agreement")
    agr.add_argument("a", type=Path)
    agr.add_argument("b", type=Path)
    ev = sub.add_parser("eval")
    ev.add_argument("labels", type=Path)
    ev.add_argument("predictions", type=Path)
    ev.add_argument("--t0", type=float, required=True)
    ev.add_argument("--out", type=Path)
    be = sub.add_parser("bench")
    be.add_argument("kind", choices=["synth", "audio", "rf", "watermark"])
    be.add_argument("--out", type=Path, default=Path("ml/runs/synth"))
    be.add_argument("--fps", type=float, default=8.0)
    be.add_argument("--provider", default="auto")
    args = ap.parse_args(argv)

    if args.cmd == "labels" and args.action == "import":
        gts = (
            import_csv(args.source)
            if args.format == "csv"
            else import_label_studio(args.source, fps=args.fps)
        )
        for name, gt in gts.items():
            gt.validate()
            gt.save(args.out / f"{Path(name).stem}.json")
            print(f"✓ {name}: {len(gt.events)} nhãn, {len(gt.ignore)} vùng bỏ qua")
    elif args.cmd == "labels" and args.action == "agreement":
        res = agreement(GroundTruth.load(args.a), GroundTruth.load(args.b))
        print(json.dumps(res, ensure_ascii=False, indent=1))
        low = [b for b, v in res.items() if v["kappa"] == v["kappa"] and v["kappa"] < 0.7]
        if low:
            print(f"κ < 0,7 ở: {', '.join(low)} — cần thống nhất lại hướng dẫn", file=sys.stderr)
            return 2
    elif args.cmd == "eval":
        results = []
        for gt_path in sorted(args.labels.glob("*.json")):
            gt = GroundTruth.load(gt_path)
            pred = args.predictions / f"{Path(gt.video).stem}.jsonl"
            results.append(
                match_video(gt, load_predictions(pred, args.t0) if pred.exists() else [])
            )
        out = summarize(results)
        text = json.dumps(out, ensure_ascii=False, indent=1)
        if args.out:
            args.out.write_text(text, "utf-8")
        print(text)
    elif args.cmd == "bench" and args.kind == "watermark":
        from argus_ml.watermark_eval import run as run_wm

        res = run_wm(args.out if args.out != Path("ml/runs/synth") else Path("ml/runs/watermark"))
        print(
            json.dumps(
                {k: v for k, v in res.items() if k != "attacks"}, ensure_ascii=False, indent=1
            )
        )
    elif args.cmd == "bench" and args.kind == "rf":
        from argus_ml.rf_eval import run as run_rf

        res = run_rf(args.out if args.out != Path("ml/runs/synth") else Path("ml/runs/rf"))
        print(json.dumps(res["detection"], ensure_ascii=False, indent=1))
    elif args.cmd == "bench" and args.kind == "audio":
        from argus_ml.audio_eval import run as run_audio

        res = run_audio(args.out if args.out != Path("ml/runs/synth") else Path("ml/runs/audio"))
        print(
            json.dumps(
                {k: v for k, v in res["speaker"].items() if not k.endswith("_z")}
                | {"vad": res["vad"], "elapsed_s": res["elapsed_s"]},
                ensure_ascii=False,
                indent=1,
            )
        )
    elif args.cmd == "bench":
        from argus_ml.bench import run

        rep = run(args.out, fps=args.fps, provider=args.provider)
        print(json.dumps(rep["summary"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
