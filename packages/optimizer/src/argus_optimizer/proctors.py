"""Bài toán 2 — Phân công giám thị (Phần VI.5 của kế hoạch).

Ràng buộc cứng
  (1) đủ số giám thị mỗi phòng-ca (thường 2), trong đó ≥ 1 người đủ điều kiện "giám thị 1"
  (2) chỉ phân khi rảnh; mỗi người tối đa 1 phòng trong các ca chồng lấn thời gian
  (3) xung đột lợi ích: dạy môn đang thi / chủ nhiệm lớp đang thi / có người thân dự thi trong phòng
  (4) tải tối đa mỗi ngày
  (5) hai ca liên tiếp ở hai tòa nhà khác nhau phải cách nhau ≥ Δ phút
  (6) một cặp giám thị không coi chung quá N lần (tăng tính độc lập)
Mục tiêu: min (tải lớn nhất − tải nhỏ nhất) → công bằng; nhiễu ngẫu nhiên có seed.

Vô nghiệm ⇒ mỗi nhóm ràng buộc gắn một "biến giả định" (assumption literal); CP-SAT trả về tập
giả định đủ gây vô nghiệm ⇒ diễn giải thành câu tiếng Việt cho người lập lịch.
"""

from __future__ import annotations

import random
import time
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import combinations

from ortools.sat.python import cp_model


@dataclass(frozen=True)
class ProctorSpec:
    id: str
    name: str
    can_lead: bool = True
    unavailable_slots: frozenset[str] = frozenset()
    subjects: frozenset[str] = frozenset()
    homeroom_groups: frozenset[str] = frozenset()
    related_candidates: frozenset[str] = frozenset()
    max_per_day: int = 3


@dataclass(frozen=True)
class SlotRoom:
    slot_id: str
    room_id: str
    day: str
    start_min: int
    end_min: int
    building: str = ""
    subject: str = ""
    groups: frozenset[str] = frozenset()
    candidates: frozenset[str] = frozenset()
    required: int = 2
    label: str = ""

    @property
    def key(self) -> str:
        return f"{self.slot_id}/{self.room_id}"


@dataclass
class ProctorProblem:
    proctors: list[ProctorSpec]
    slot_rooms: list[SlotRoom]
    max_pair_repeats: int = 2
    building_gap_min: int = 30
    time_limit_s: float = 10.0
    seed: int = 0


@dataclass
class ProctorSolution:
    status: str
    assignments: list[tuple[str, str, str, str]] = field(
        default_factory=list
    )  # (slot, room, proctor, duty)
    loads: dict[str, int] = field(default_factory=dict)
    load_spread: int = 0
    reasons: list[str] = field(default_factory=list)
    solve_time_s: float = 0.0


def _coi(p: ProctorSpec, k: SlotRoom) -> str | None:
    if k.subject and k.subject in p.subjects:
        return "dạy môn đang thi"
    if p.homeroom_groups & k.groups:
        return "chủ nhiệm lớp đang thi"
    if p.related_candidates & k.candidates:
        return "có người thân dự thi trong phòng"
    return None


def _overlap(a: SlotRoom, b: SlotRoom) -> bool:
    return a.day == b.day and a.start_min < b.end_min and b.start_min < a.end_min


def solve_proctors(problem: ProctorProblem) -> ProctorSolution:
    t0 = time.perf_counter()
    P, K = problem.proctors, problem.slot_rooms
    m = cp_model.CpModel()
    rng = random.Random(problem.seed)
    a = {(pi, ki): m.new_bool_var(f"a_{pi}_{ki}") for pi in range(len(P)) for ki in range(len(K))}

    # Biến giả định cho từng nhóm ràng buộc (để giải thích khi vô nghiệm)
    assumptions: dict[int, str] = {}

    def enforce(label: str) -> cp_model.IntVar:
        lit = m.new_bool_var(f"en_{len(assumptions)}")
        assumptions[lit.index] = label
        return lit

    coi_lit = enforce(
        "Quy tắc xung đột lợi ích (không coi thi môn mình dạy/lớp mình chủ nhiệm/có người thân)"
    )
    avail_lit = enforce("Lịch bận của giám thị")
    gap_lit = enforce(f"Khoảng nghỉ ≥ {problem.building_gap_min} phút khi đổi tòa nhà")
    pair_lit = enforce(f"Một cặp giám thị không coi chung quá {problem.max_pair_repeats} lần")

    for pi, p in enumerate(P):
        for ki, k in enumerate(K):
            if _coi(p, k):
                m.add(a[pi, ki] == 0).only_enforce_if(coi_lit)
            if k.slot_id in p.unavailable_slots:
                m.add(a[pi, ki] == 0).only_enforce_if(avail_lit)

    for ki, k in enumerate(K):
        lit = enforce(
            f"Phòng-ca {k.label or k.key} cần {k.required} giám thị (≥1 người làm giám thị 1)"
        )
        m.add(sum(a[pi, ki] for pi in range(len(P))) == k.required).only_enforce_if(lit)
        leads = [a[pi, ki] for pi, p in enumerate(P) if p.can_lead]
        m.add(sum(leads) >= 1).only_enforce_if(lit)

    # (2) không ở hai nơi cùng lúc — ràng buộc vật lý, luôn cứng
    for k1, k2 in combinations(range(len(K)), 2):
        if _overlap(K[k1], K[k2]):
            for pi in range(len(P)):
                m.add_bool_or([a[pi, k1].Not(), a[pi, k2].Not()])

    # (4) tải tối đa mỗi ngày
    days = sorted({k.day for k in K})
    for pi, p in enumerate(P):
        for d in days:
            lit = enforce(f"Tải tối đa {p.max_per_day} ca/ngày của {p.name} ngày {d}")
            m.add(
                sum(a[pi, ki] for ki, k in enumerate(K) if k.day == d) <= p.max_per_day
            ).only_enforce_if(lit)

    # (5) khoảng nghỉ khi đổi tòa nhà
    for k1, k2 in combinations(range(len(K)), 2):
        x, y = K[k1], K[k2]
        if (
            x.day != y.day
            or not x.building
            or not y.building
            or x.building == y.building
            or _overlap(x, y)
        ):
            continue
        gap = (y.start_min - x.end_min) if x.end_min <= y.start_min else (x.start_min - y.end_min)
        if 0 <= gap < problem.building_gap_min:
            for pi in range(len(P)):
                m.add_bool_or([a[pi, k1].Not(), a[pi, k2].Not()]).only_enforce_if(gap_lit)

    # (6) hạn chế cặp lặp lại (chỉ khi quy mô vừa phải để mô hình không phình quá)
    if len(P) <= 80 and len(K) > problem.max_pair_repeats:
        for p1, p2 in combinations(range(len(P)), 2):
            together = []
            for ki in range(len(K)):
                z = m.new_bool_var(f"z_{p1}_{p2}_{ki}")
                m.add_bool_and([a[p1, ki], a[p2, ki]]).only_enforce_if(z)
                m.add_bool_or([a[p1, ki].Not(), a[p2, ki].Not(), z])
                together.append(z)
            m.add(sum(together) <= problem.max_pair_repeats).only_enforce_if(pair_lit)

    loads = [m.new_int_var(0, len(K), f"load_{pi}") for pi in range(len(P))]
    for pi in range(len(P)):
        m.add(loads[pi] == sum(a[pi, ki] for ki in range(len(K))))
    hi, lo = m.new_int_var(0, len(K), "hi"), m.new_int_var(0, len(K), "lo")
    m.add_max_equality(hi, loads)
    m.add_min_equality(lo, loads)
    noise = sum(rng.randint(0, 3) * v for v in a.values())
    m.minimize(100 * (hi - lo) + noise)
    m.add_assumptions([m.get_bool_var_from_proto_index(i) for i in assumptions])

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = problem.time_limit_s
    solver.parameters.random_seed = problem.seed
    solver.parameters.num_workers = 1  # tìm tập giả định gây vô nghiệm ổn định nhất với 1 luồng
    status = solver.solve(m)
    elapsed = time.perf_counter() - t0
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        assignments: list[tuple[str, str, str, str]] = []
        for ki, k in enumerate(K):
            chosen = [pi for pi in range(len(P)) if solver.value(a[pi, ki])]
            chosen.sort(key=lambda pi: (not P[pi].can_lead, solver.value(loads[pi]), P[pi].id))
            for rank, pi in enumerate(chosen):
                duty = "GT1" if rank == 0 else "GT2"
                assignments.append((k.slot_id, k.room_id, P[pi].id, duty))
        load_map = {P[pi].id: int(solver.value(loads[pi])) for pi in range(len(P))}
        return ProctorSolution(
            "OPTIMAL" if status == cp_model.OPTIMAL else "FEASIBLE",
            assignments,
            load_map,
            max(load_map.values(), default=0) - min(load_map.values(), default=0),
            [],
            elapsed,
        )
    if status == cp_model.INFEASIBLE:
        core = [
            assumptions[i]
            for i in solver.sufficient_assumptions_for_infeasibility()
            if i in assumptions
        ]
        need = sum(k.required for k in K)
        reasons = [f"Không thể phân công: tổng nhu cầu {need} lượt, có {len(P)} giám thị."]
        reasons += [f"Mâu thuẫn giữa các ràng buộc: {r}" for r in core] or [
            "Không xác định được tập mâu thuẫn tối thiểu"
        ]
        return ProctorSolution("INFEASIBLE", reasons=reasons, solve_time_s=elapsed)
    return ProctorSolution(
        "UNKNOWN",
        reasons=["Hết thời gian giải — tăng time_limit hoặc giảm quy mô"],
        solve_time_s=elapsed,
    )


def by_day(slot_rooms: list[SlotRoom]) -> dict[str, list[SlotRoom]]:
    out: dict[str, list[SlotRoom]] = defaultdict(list)
    for k in slot_rooms:
        out[k.day].append(k)
    return out
