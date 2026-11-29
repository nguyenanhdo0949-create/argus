"""Đo bộ tối ưu lập kế hoạch thi (CP-SAT) trên một kỳ thi cỡ thật — số liệu cho docs/evaluation/optimizer.md.

    uv run python scripts/bench_optimizer.py --candidates 1000 --seed 1 --out var/bench/optimizer.json

Kịch bản (tổng hợp, không có dữ liệu người thật): một điểm thi THPT, N thí sinh thuộc 24 lớp, phòng 24 chỗ (lưới 4×6,
bàn cách 1,2 m × 1,1 m), 4 mã đề, 2% thí sinh cần chỗ hỗ trợ, 20 cặp "cần tách xa" (anh chị em/nghi vấn cũ);
3 ngày × 2 buổi, mỗi phòng 2 giám thị, ~25% giáo viên dạy đúng môn thi của buổi (xung đột lợi ích), 10% bận một buổi.
Các bước: (1) chia phòng; (2) xếp chỗ + mã đề từng phòng bằng CP-SAT (độc lập ⇒ song song được); (3) phân công giám
thị toàn kỳ bằng CP-SAT. Mọi lời giải được kiểm lại bằng bộ kiểm độc lập `check_solution` / ràng buộc cứng.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from argus_optimizer import (
    CandidateSpec,
    RoomCapacity,
    SeatingProblem,
    SeatSpec,
    check_solution,
    distribute_to_rooms,
    solve_seating,
)
from argus_optimizer.proctors import ProctorProblem, ProctorSpec, SlotRoom, solve_proctors

ROWS, COLS = 4, 6
SUBJECTS = ["Toán", "Ngữ văn", "Tiếng Anh", "Vật lí", "Hóa học", "Sinh học"]


def grid(room: str) -> list[SeatSpec]:
    return [
        SeatSpec(f"{chr(65 + r)}{c + 1}", r, c, c * 1.2, r * 1.1, accessible=(r == 0 and c < 2))
        for r in range(ROWS)
        for c in range(COLS)
    ]


def seat_room(
    args: tuple[str, list[CandidateSpec], list[tuple[str, str]], int, float],
) -> dict[str, object]:
    room, cands, pairs, seed, limit = args
    ids = {c.id for c in cands}
    prob = SeatingProblem(
        grid(room),
        cands,
        ["101", "102", "103", "104"],
        conflict_pairs=[p for p in pairs if p[0] in ids and p[1] in ids],
        seed=seed,
        time_limit_s=limit,
    )
    t0 = time.perf_counter()
    sol = solve_seating(prob)
    wall = time.perf_counter() - t0
    errors = check_solution(prob, sol)
    return {
        "room": room,
        "n": len(cands),
        "status": sol.status,
        "method": sol.method,
        "wall_s": wall,
        "group_adjacencies": sol.group_adjacencies,
        "variant_conflicts": sol.variant_conflicts,
        "balance_spread": max(sol.balance.values()) - min(sol.balance.values())
        if sol.balance
        else 0,
        "violations": errors,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument(
        "--room-limit-s", type=float, default=10.0, help="Giới hạn thời gian CP-SAT mỗi phòng"
    )
    ap.add_argument("--workers", type=int, default=4, help="Số tiến trình xếp chỗ song song")
    ap.add_argument(
        "--proctor-limit-s",
        type=float,
        default=60.0,
        help="Giới hạn thời gian CP-SAT phân công giám thị",
    )
    ap.add_argument(
        "--proctor-slack",
        type=float,
        default=1.6,
        help="Số giám thị so với mức tối thiểu (1,6 = dư 60%%; 1,1 = kịch bản chặt)",
    )
    ap.add_argument(
        "--proctor-workers",
        type=int,
        default=0,
        help="Số luồng CP-SAT phân công giám thị (0 = tự chọn như Console)",
    )
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    rng = random.Random(a.seed)  # noqa: S311 — dữ liệu thử tái lập được, không phải mật mã

    n = a.candidates
    cands = [
        CandidateSpec(
            f"TS{i:05d}", group=f"12A{i % 24 + 1:02d}", needs_accessible=rng.random() < 0.02
        )
        for i in range(n)
    ]
    n_rooms = -(-n // (ROWS * COLS)) + 1  # thêm 1 phòng dự phòng
    rooms = [
        RoomCapacity(f"P{r + 1:03d}", ROWS * COLS, accessible_capacity=2) for r in range(n_rooms)
    ]
    pairs = [tuple(rng.sample([c.id for c in cands], 2)) for _ in range(20)]

    t0 = time.perf_counter()
    by_room = distribute_to_rooms(cands, rooms, seed=a.seed)
    t_dist = time.perf_counter() - t0

    jobs = [
        (room, members, pairs, a.seed, a.room_limit_s)
        for room, members in by_room.items()
        if members
    ]
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        seating = list(ex.map(seat_room, jobs))
    t_seat_wall = time.perf_counter() - t0

    # Phân công giám thị: 3 ngày × 2 buổi, mỗi phòng có thí sinh cần 2 giám thị
    slots = [
        (
            f"N{d + 1}-{'S' if s == 0 else 'C'}",
            f"2026-06-{25 + d}",
            7 * 60 + 30 if s == 0 else 14 * 60,
        )
        for d in range(3)
        for s in range(2)
    ]
    used_rooms = [r for r, m in by_room.items() if m]
    slot_rooms = [
        SlotRoom(
            slot_id=sid,
            room_id=room,
            day=day,
            start_min=start,
            end_min=start + 150,
            building="A" if int(room[1:]) <= len(used_rooms) // 2 else "B",
            subject=SUBJECTS[i % len(SUBJECTS)],
            groups=frozenset(c.group for c in by_room[room] if c.group),
            candidates=frozenset(c.id for c in by_room[room]),
            required=2,
        )
        for i, (sid, day, start) in enumerate(slots)
        for room in used_rooms
    ]
    need = len(slot_rooms) * 2
    n_proctors = (
        int(need / 6 * a.proctor_slack) + 4
    )  # tối đa 2 buổi/ngày × 3 ngày; dư theo --proctor-slack
    proctors = []
    for k in range(n_proctors):
        proctors.append(
            ProctorSpec(
                id=f"GV{k:03d}",
                name=f"Giáo viên {k:03d}",
                can_lead=rng.random() < 0.8,
                unavailable_slots=frozenset({rng.choice(slots)[0]})
                if rng.random() < 0.10
                else frozenset(),
                subjects=frozenset({rng.choice(SUBJECTS)}) if rng.random() < 0.25 else frozenset(),
                homeroom_groups=frozenset({f"12A{k % 24 + 1:02d}"}) if k < 24 else frozenset(),
                max_per_day=2,
            )
        )
    t0 = time.perf_counter()
    psol = solve_proctors(
        ProctorProblem(
            proctors,
            slot_rooms,
            time_limit_s=a.proctor_limit_s,
            seed=a.seed,
            num_workers=a.proctor_workers,
        )
    )
    t_proc = time.perf_counter() - t0
    # Kiểm tra ràng buộc cứng độc lập: đủ người, không trùng buổi, không xung đột lợi ích, không quá tải/ngày
    by_key: dict[str, list[str]] = {}
    for slot, room, pid, _duty in psol.assignments:
        by_key.setdefault(f"{slot}/{room}", []).append(pid)
    spec = {p.id: p for p in proctors}
    sr = {k.key: k for k in slot_rooms}
    hard = 0
    for key, pids in by_key.items():
        k = sr[key]
        hard += int(len(pids) != k.required)
        for pid in pids:
            p = spec[pid]
            hard += int(
                k.slot_id in p.unavailable_slots
                or k.subject in p.subjects
                or bool(p.homeroom_groups & k.groups)
            )
    per_slot: dict[tuple[str, str], int] = {}
    per_day: dict[tuple[str, str], int] = {}
    for slot, room, pid, _ in psol.assignments:
        per_slot[(slot, pid)] = per_slot.get((slot, pid), 0) + 1
        per_day[(sr[f"{slot}/{room}"].day, pid)] = (
            per_day.get((sr[f"{slot}/{room}"].day, pid), 0) + 1
        )
    hard += sum(1 for v in per_slot.values() if v > 1) + sum(
        1 for (_d, pid), v in per_day.items() if v > spec[pid].max_per_day
    )

    walls = [r["wall_s"] for r in seating]
    result = {
        "candidates": n,
        "rooms": len(used_rooms),
        "distribute_s": round(t_dist, 4),
        "seating_wall_s": round(t_seat_wall, 2),
        "seating_workers": a.workers,
        "seating_per_room_s": {
            "median": round(statistics.median(walls), 3),
            "p95": round(sorted(walls)[int(0.95 * (len(walls) - 1))], 3),
            "max": round(max(walls), 3),
        },
        "seating_status": {
            s: sum(1 for r in seating if r["status"] == s) for s in {r["status"] for r in seating}
        },
        "seating_violations": sum(len(r["violations"]) for r in seating),  # type: ignore[arg-type]
        "group_adjacencies": sum(r["group_adjacencies"] for r in seating),  # type: ignore[misc]
        "variant_conflicts": sum(r["variant_conflicts"] for r in seating),  # type: ignore[misc]
        "max_variant_spread_in_room": max(r["balance_spread"] for r in seating),  # type: ignore[type-var]
        "proctor_status": psol.status,
        "proctor_slot_rooms": len(slot_rooms),
        "proctors": n_proctors,
        "proctor_slack": a.proctor_slack,
        "proctor_workers": a.proctor_workers,
        "proctor_assignments": len(psol.assignments),
        "proctor_limit_s": a.proctor_limit_s,
        "proctor_solve_s": round(t_proc, 2),
        "proctor_load_spread": psol.load_spread,
        "proctor_hard_violations": hard,
        "proctor_reasons": psol.reasons[:5],
        "proctor_notes": psol.notes,
        "machine": "i7-13620H (10C/16T), Windows 11, Python 3.12, OR-Tools CP-SAT",
    }
    print(json.dumps(result, ensure_ascii=False, indent=1))
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(
            json.dumps(result, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n"
        )


if __name__ == "__main__":
    main()
