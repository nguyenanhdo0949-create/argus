"""Bài toán 1 — Xếp chỗ ngồi & phân bổ mã đề (Phần VI.4 của kế hoạch).

Ràng buộc CỨNG
  (1) mỗi thí sinh đúng 1 ghế            (2) mỗi ghế tối đa 1 thí sinh
  (3) ghế có người nhận đúng 1 mã đề     (4) hai ghế kề nhau (kể cả chéo) khác mã đề
  (5) tách các cặp xung đột ≥ d_min      (6) thí sinh cần hỗ trợ đặc biệt chỉ ngồi ghế phù hợp
Ràng buộc MỀM (có phạt)
  (7) cân bằng số lượng mỗi mã đề — mềm vì có cấu hình không thể cân bằng
      (vd lưới 3×3: ghế giữa kề cả 8 ghế còn lại nên màu của nó chỉ xuất hiện đúng 1 lần)
  (8) hạn chế người cùng nhóm/lớp ngồi kề nhau
Mục tiêu: phạt(8) + phạt(7) + nhiễu ngẫu nhiên có seed (xếp "ngẫu nhiên công bằng", tái lập được).

Mệnh đề (đồ thị vua): với lưới đầy đủ và kề 8 hướng cần ≥ 4 mã đề; phép gán
v(r, c) = 2·(r mod 2) + (c mod 2) là lời giải hợp lệ — dùng làm phương án dự phòng.
"""

from __future__ import annotations

import math
import random
import time
from collections import defaultdict
from dataclasses import dataclass, field

from ortools.sat.python import cp_model


@dataclass(frozen=True)
class SeatSpec:
    id: str
    row: int
    col: int
    x: float
    y: float
    accessible: bool = False


@dataclass(frozen=True)
class CandidateSpec:
    id: str
    group: str | None = None
    needs_accessible: bool = False


@dataclass
class SeatingProblem:
    seats: list[SeatSpec]
    candidates: list[CandidateSpec]
    variants: list[str]
    neighbor_distance: float = 1.75
    separate_groups: bool = True
    conflict_pairs: list[tuple[str, str]] = field(default_factory=list)
    min_conflict_distance: float = 2.5
    seed: int = 0
    time_limit_s: float = 10.0
    group_penalty: int = 1000
    balance_penalty: int = 200


@dataclass
class SeatingSolution:
    status: str
    assignment: dict[str, str]
    variant_of_seat: dict[str, str]
    group_adjacencies: int
    variant_conflicts: int
    balance: dict[str, int]
    solve_time_s: float
    seed: int
    method: str
    messages: list[str] = field(default_factory=list)


def _dist(a: SeatSpec, b: SeatSpec) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def neighbor_pairs(seats: list[SeatSpec], distance: float) -> list[tuple[int, int]]:
    return [
        (i, j)
        for i in range(len(seats))
        for j in range(i + 1, len(seats))
        if _dist(seats[i], seats[j]) <= distance + 1e-9
    ]


def check_solution(problem: SeatingProblem, sol: SeatingSolution) -> list[str]:
    """Kiểm tra độc lập mọi ràng buộc CỨNG — dùng trong kiểm thử thuộc tính và báo cáo ràng buộc."""
    errors: list[str] = []
    seat_by_id = {s.id: s for s in problem.seats}
    if set(sol.assignment) != {c.id for c in problem.candidates}:
        errors.append("Có thí sinh chưa được xếp chỗ")
    used = list(sol.assignment.values())
    if len(used) != len(set(used)):
        errors.append("Một ghế có nhiều hơn một thí sinh")
    for c in problem.candidates:
        sid = sol.assignment.get(c.id)
        if sid and c.needs_accessible and not seat_by_id[sid].accessible:
            errors.append(f"Thí sinh {c.id} cần ghế hỗ trợ đặc biệt")
    for sid in used:
        if sid not in sol.variant_of_seat or sol.variant_of_seat[sid] not in problem.variants:
            errors.append(f"Ghế {sid} chưa có mã đề hợp lệ")
    occupied = set(used)
    idx = {s.id: i for i, s in enumerate(problem.seats)}
    for i, j in neighbor_pairs(problem.seats, problem.neighbor_distance):
        a, b = problem.seats[i].id, problem.seats[j].id
        if (
            a in occupied
            and b in occupied
            and sol.variant_of_seat.get(a) == sol.variant_of_seat.get(b)
        ):
            errors.append(f"Ghế kề nhau {a}–{b} trùng mã đề")
    for a, b in problem.conflict_pairs:
        sa, sb = sol.assignment.get(a), sol.assignment.get(b)
        if (
            sa
            and sb
            and _dist(problem.seats[idx[sa]], problem.seats[idx[sb]])
            < problem.min_conflict_distance
        ):
            errors.append(f"Cặp xung đột {a}–{b} ngồi quá gần")
    return errors


def _stats(
    problem: SeatingProblem, assignment: dict[str, str], variants: dict[str, str]
) -> tuple[int, int, dict[str, int]]:
    group_of = {c.id: c.group for c in problem.candidates}
    cand_at = {s: c for c, s in assignment.items()}
    adj = vconf = 0
    for i, j in neighbor_pairs(problem.seats, problem.neighbor_distance):
        a, b = problem.seats[i].id, problem.seats[j].id
        if a in cand_at and b in cand_at:
            ga, gb = group_of[cand_at[a]], group_of[cand_at[b]]
            if ga is not None and ga == gb:
                adj += 1
            if variants.get(a) == variants.get(b):
                vconf += 1
    balance = dict.fromkeys(problem.variants, 0)
    for sid in assignment.values():
        balance[variants[sid]] += 1
    return adj, vconf, balance


def solve_seating(problem: SeatingProblem) -> SeatingSolution:
    t0 = time.perf_counter()
    seats, cands, variants = problem.seats, problem.candidates, problem.variants
    n, nv = len(cands), len(variants)
    msgs: list[str] = []
    if n == 0:
        return SeatingSolution(
            "OPTIMAL", {}, {}, 0, 0, dict.fromkeys(variants, 0), 0.0, problem.seed, "trivial"
        )
    if nv == 0:
        raise ValueError("Cần ít nhất 1 mã đề")
    if n > len(seats):
        return SeatingSolution(
            "INFEASIBLE",
            {},
            {},
            0,
            0,
            {},
            0.0,
            problem.seed,
            "precheck",
            [f"Không đủ ghế: {n} thí sinh nhưng chỉ có {len(seats)} ghế"],
        )
    need_acc = sum(c.needs_accessible for c in cands)
    have_acc = sum(s.accessible for s in seats)
    if need_acc > have_acc:
        return SeatingSolution(
            "INFEASIBLE",
            {},
            {},
            0,
            0,
            {},
            0.0,
            problem.seed,
            "precheck",
            [f"Cần {need_acc} ghế hỗ trợ đặc biệt nhưng phòng chỉ có {have_acc}"],
        )
    if nv < 4:
        msgs.append(
            f"Chỉ có {nv} mã đề: không thể tách mọi cặp ghế kề chéo — khuyến nghị dùng ≥ 4 mã đề"
        )

    rng = random.Random(problem.seed)
    m = cp_model.CpModel()
    allowed = {
        ci: [si for si, s in enumerate(seats) if s.accessible or not c.needs_accessible]
        for ci, c in enumerate(cands)
    }
    x: dict[tuple[int, int], cp_model.IntVar] = {}
    for ci, sis in allowed.items():
        for si in sis:
            x[ci, si] = m.new_bool_var(f"x_{ci}_{si}")
    by_seat: dict[int, list[cp_model.IntVar]] = defaultdict(list)
    for (_ci, si), var in x.items():
        by_seat[si].append(var)
    for ci, sis in allowed.items():
        m.add_exactly_one(x[ci, si] for si in sis)
    for si in range(len(seats)):
        m.add_at_most_one(by_seat[si])

    y = {(si, v): m.new_bool_var(f"y_{si}_{v}") for si in range(len(seats)) for v in range(nv)}
    for si in range(len(seats)):
        m.add(sum(y[si, v] for v in range(nv)) == sum(by_seat[si]))
    pairs = neighbor_pairs(seats, problem.neighbor_distance)
    if nv >= 2:
        for i, j in pairs:
            for v in range(nv):
                m.add_bool_or([y[i, v].Not(), y[j, v].Not()])

    # (7) cân bằng mã đề — mềm
    lo, hi = n // nv, -(-n // nv)
    slack = []
    for v in range(nv):
        count = sum(y[si, v] for si in range(len(seats)))
        s_lo, s_hi = m.new_int_var(0, n, f"slo_{v}"), m.new_int_var(0, n, f"shi_{v}")
        m.add(count + s_lo >= lo)
        m.add(count - s_hi <= hi)
        slack += [s_lo, s_hi]

    # (8) cùng nhóm ngồi kề — mềm
    penalties: list[cp_model.IntVar] = []
    if problem.separate_groups:
        groups: dict[str, list[int]] = defaultdict(list)
        for ci, c in enumerate(cands):
            if c.group:
                groups[c.group].append(ci)
        for g, members in groups.items():
            if len(members) < 2:
                continue
            occ = {si: [x[ci, si] for ci in members if (ci, si) in x] for si in range(len(seats))}
            for i, j in pairs:
                if occ[i] and occ[j]:
                    viol = m.new_bool_var(f"g_{g}_{i}_{j}")
                    m.add(sum(occ[i]) + sum(occ[j]) <= 1 + viol)
                    penalties.append(viol)

    # (5) cặp xung đột — cứng
    cid_index = {c.id: ci for ci, c in enumerate(cands)}
    for a, b in problem.conflict_pairs:
        ia, ib = cid_index.get(a), cid_index.get(b)
        if ia is None or ib is None:
            continue
        for si in allowed[ia]:
            for sj in allowed[ib]:
                if si != sj and _dist(seats[si], seats[sj]) < problem.min_conflict_distance:
                    m.add_bool_or([x[ia, si].Not(), x[ib, sj].Not()])

    noise = sum(rng.randint(0, 9) * var for var in x.values())
    m.minimize(
        problem.group_penalty * sum(penalties) + problem.balance_penalty * sum(slack) + noise
    )

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = problem.time_limit_s
    solver.parameters.random_seed = problem.seed
    solver.parameters.num_workers = 8
    status = solver.solve(m)
    elapsed = time.perf_counter() - t0
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        assignment = {
            cands[ci].id: seats[si].id for (ci, si), var in x.items() if solver.value(var)
        }
        vos = {seats[si].id: variants[v] for (si, v), var in y.items() if solver.value(var)}
        adj, vconf, balance = _stats(problem, assignment, vos)
        name = "OPTIMAL" if status == cp_model.OPTIMAL else "FEASIBLE"
        if adj:
            msgs.append(
                f"{adj} cặp ghế kề nhau có thí sinh cùng nhóm (không thể tránh hoàn toàn với sĩ số hiện tại)"
            )
        if max(balance.values()) - min(balance.values()) > 1:
            msgs.append("Không thể chia đều tuyệt đối số lượng mã đề do hình học phòng")
        return SeatingSolution(
            name, assignment, vos, adj, vconf, balance, elapsed, problem.seed, "cp-sat", msgs
        )
    if status == cp_model.INFEASIBLE:
        return SeatingSolution(
            "INFEASIBLE",
            {},
            {},
            0,
            0,
            {},
            elapsed,
            problem.seed,
            "cp-sat",
            [
                *msgs,
                "Không tồn tại cách xếp thỏa mọi ràng buộc cứng (kiểm tra cặp xung đột / ghế hỗ trợ / số mã đề)",
            ],
        )
    return _greedy_fallback(
        problem, elapsed, [*msgs, "Hết thời gian giải — dùng phương án dự phòng (tô màu 2×2)"]
    )


def _greedy_fallback(problem: SeatingProblem, elapsed: float, msgs: list[str]) -> SeatingSolution:
    rng = random.Random(problem.seed)
    groups: dict[str | None, list[CandidateSpec]] = defaultdict(list)
    for c in problem.candidates:
        groups[c.group].append(c)
    for g in groups.values():
        rng.shuffle(g)
    order: list[CandidateSpec] = []
    while any(groups.values()):
        for key in sorted(groups, key=lambda k: -len(groups[k])):
            if groups[key]:
                order.append(groups[key].pop())
    acc_c = [c for c in order if c.needs_accessible]
    other_c = [c for c in order if not c.needs_accessible]
    acc_s = [s for s in sorted(problem.seats, key=lambda s: (s.row, s.col)) if s.accessible]
    free = [s for s in sorted(problem.seats, key=lambda s: (s.row, s.col)) if not s.accessible]
    assignment = {c.id: s.id for c, s in zip(acc_c, acc_s, strict=False)}
    remaining = acc_s[len(acc_c) :] + free
    assignment.update({c.id: s.id for c, s in zip(other_c, remaining, strict=False)})
    nv = len(problem.variants)
    vos = {
        s.id: problem.variants[(2 * (s.row % 2) + (s.col % 2)) % nv]
        for s in problem.seats
        if s.id in assignment.values()
    }
    adj, vconf, balance = _stats(problem, assignment, vos)
    return SeatingSolution(
        "FEASIBLE",
        assignment,
        vos,
        adj,
        vconf,
        balance,
        elapsed,
        problem.seed,
        "fallback-2x2",
        msgs,
    )
