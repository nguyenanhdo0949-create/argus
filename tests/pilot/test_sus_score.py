"""Tính điểm SUS (scripts/sus_score.py) — giá trị chuẩn theo định nghĩa của Brooke (1996)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "sus_score", Path(__file__).resolve().parents[2] / "scripts" / "sus_score.py"
)
assert _spec and _spec.loader
sus = importlib.util.module_from_spec(_spec)
sys.modules["sus_score"] = sus  # dataclass cần tìm thấy mô-đun
_spec.loader.exec_module(sus)


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        ([3] * 10, 50.0),
        ([5, 1] * 5, 100.0),
        ([1, 5] * 5, 0.0),
        ([4, 2] * 5, 75.0),
        ([5, 2, 4, 1, 4, 2, 5, 1, 4, 3], 82.5),
    ],
)
def test_scores(answers: list[int], expected: float) -> None:
    assert sus.sus_score(answers) == expected


@pytest.mark.parametrize("bad", [[3] * 9, [3] * 11, [0] + [3] * 9, [6] + [3] * 9])
def test_rejects_incomplete_or_out_of_scale(bad: list[int]) -> None:
    with pytest.raises(ValueError):
        sus.sus_score(bad)


def test_grades_follow_sauro_lewis_scale() -> None:
    assert sus.grade(84.1) == "A+"
    assert sus.grade(68.0) == "C"
    assert sus.grade(51.6) == "F"


def test_report_counts_rejected_rows_and_ci(tmp_path: Path) -> None:
    rows = ["respondent,role,q1,q2,q3,q4,q5,q6,q7,q8,q9,q10"]
    rows += [f"r{i},giám thị,4,2,4,2,4,2,4,2,4,2" for i in range(5)]
    rows += ["r9,giám thị,4,2,4,2,4,2,4,2,4,", "r10,trưởng điểm,5,1,5,1,5,1,5,1,5,1"]
    p = tmp_path / "sus.csv"
    p.write_text("\n".join(rows) + "\n", encoding="utf-8")
    ok, rejected = sus.load(p)
    assert len(ok) == 6 and rejected == ["r9"]
    s = sus.summarize([x[2] for x in ok])
    assert s.ci_low < s.mean < s.ci_high
    text = sus.report(ok, rejected)
    assert "bị loại" in text and "chưa đủ để kết luận" in text
