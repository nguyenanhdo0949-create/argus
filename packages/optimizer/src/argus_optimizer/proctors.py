"""Bài toán 2 — Phân công giám thị (Phần VI.5 của kế hoạch).

Ràng buộc cứng
  (1) đủ số giám thị mỗi phòng-ca (thường 2), trong đó ≥ 1 người đủ điều kiện "giám thị 1"
  (2) chỉ phân khi rảnh; mỗi người tối đa 1 phòng trong các ca chồng lấn thời gian
  (3) xung đột lợi ích: dạy môn đang thi / chủ nhiệm lớp đang thi / có người thân dự thi trong phòng
  (4) tải tối đa mỗi ngày
  (5) hai ca liên tiếp ở hai tòa nhà khác nhau phải cách nhau ≥ Δ phút
  (6) một cặp giám thị không coi chung quá N lần (tăng tính độc lập)
Mục tiêu: min (tải lớn nhất − tải nhỏ nhất) → công bằng; ngẫu nhiên hóa có seed qua lời giải gợi ý.

Trình tự giải:
  1. Tham lam theo thời gian (người ít việc trước, hòa thì ngẫu nhiên theo seed) rồi cân bằng cục bộ (chuyển lượt
     coi từ người tải cao sang người tải thấp khi không vi phạm gì). Qua bộ kiểm ràng buộc cứng độc lập và đạt cận
     dưới độ chênh tải (0 nếu tổng lượt chia hết cho số người, ngược lại 1) ⇒ đã tối ưu, trả ngay.
  2. Còn lại: CP-SAT với mọi ràng buộc là cứng, lấy lời giải bước 1 làm gợi ý đầy đủ.
  3. CP-SAT báo vô nghiệm ⇒ dựng lại mô hình, mỗi nhóm ràng buộc gắn một "biến giả định" (assumption literal);
     CP-SAT trả về tập giả định đủ gây vô nghiệm ⇒ diễn giải thành câu tiếng Việt cho người lập lịch.

Mô hình gọn để giải được kỳ thi lớn:
  - (2) viết bằng AtMostOne trên các nhóm phòng-ca cùng chứa một thời điểm. Lịch ca là đồ thị khoảng nên mọi cặp
    chồng lấn nằm chung ít nhất một nhóm như vậy; thay cho một mệnh đề cho TỪNG cặp phòng × từng người
    (3.000 thí sinh: ~19 triệu mệnh đề → ~2.400 ràng buộc).
  - (5) viết theo nhóm (ngày, giờ, tòa nhà) thay cho từng cặp phòng.
  - (6) thêm ngay khi ít người (≤ `eager_pairs_max_proctors`); đông người thì thêm dần đúng các cặp đang vi phạm
    rồi giải lại, lấy lời giải trước làm gợi ý (sinh ràng buộc lười).
  - Gợi ý ĐẦY ĐỦ mọi biến (CP-SAT 1 luồng chỉ dùng ngay gợi ý trọn vẹn); mô hình lớn dùng presolve nhẹ.
    Nếu CP-SAT hết giờ mà lời giải bước 1 đã đủ người và qua bộ kiểm ràng buộc cứng thì trả lời giải đó.
"""

from __future__ import annotations

import os
import random
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any

from ortools.sat.python import cp_model

MAX_PAIR_ROUNDS = 8  # số vòng tối đa thêm ràng buộc lặp cặp lười
LIGHT_PRESOLVE_VARS = 60_000  # số biến gán (người × phòng-ca) trên ngưỡng này ⇒ presolve nhẹ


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
    # 0 = tự chọn ≤ 8 luồng: kịch bản chặt cần danh mục song song của CP-SAT (dư 10% giám thị: 1 luồng không ra
    # lời giải trong 30 s, 8 luồng có). Lời giải thích vô nghiệm luôn giải lại 1 luồng cho ổn định.
    num_workers: int = 0
    eager_pairs_max_proctors: int = 80  # đông hơn ⇒ ràng buộc lặp cặp được thêm dần (lười)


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
    notes: list[str] = field(default_factory=list)  # thông tin cách giải (không phải lỗi)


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


def _too_close(a: SlotRoom, b: SlotRoom, gap_min: int) -> bool:
    """Hai ca không chồng lấn ở hai tòa nhà khác nhau mà khoảng nghỉ < Δ phút."""
    if a.day != b.day or not a.building or not b.building or a.building == b.building:
        return False
    if _overlap(a, b):
        return False
    gap = (b.start_min - a.end_min) if a.end_min <= b.start_min else (a.start_min - b.end_min)
    return 0 <= gap < gap_min


def time_cliques(slot_rooms: list[SlotRoom]) -> list[list[int]]:
    """Các nhóm (cực đại) phòng-ca cùng chứa một thời điểm, theo từng ngày.

    Hai ca chồng lấn x, y (x bắt đầu trước) cùng chứa thời điểm y bắt đầu ⇒ nằm chung nhóm của thời điểm đó.
    Ca độ dài 0 được coi như dài 1 phút (chặt hơn, không bao giờ lỏng hơn `_overlap`).
    """
    by_day: dict[str, list[int]] = defaultdict(list)
    for ki, k in enumerate(slot_rooms):
        by_day[k.day].append(ki)
    found: set[frozenset[int]] = set()
    for idx in by_day.values():
        for t in sorted({slot_rooms[ki].start_min for ki in idx}):
            clique = frozenset(
                ki
                for ki in idx
                if slot_rooms[ki].start_min
                <= t
                < max(slot_rooms[ki].end_min, slot_rooms[ki].start_min + 1)
            )
            if len(clique) >= 2:
                found.add(clique)
    maximal = [c for c in found if not any(c < d for d in found)]
    return [sorted(c) for c in sorted(maximal, key=min)]


def gap_groups(slot_rooms: list[SlotRoom], gap_min: int) -> list[list[int]]:
    """Mỗi phần tử: hợp hai nhóm (ngày, giờ, tòa) quá sát nhau ⇒ một người chỉ được nhận tối đa 1 phòng trong đó."""
    groups: dict[tuple[str, int, int, str], list[int]] = defaultdict(list)
    for ki, k in enumerate(slot_rooms):
        if k.building:
            groups[(k.day, k.start_min, k.end_min, k.building)].append(ki)
    out: list[list[int]] = []
    for g1, g2 in combinations(list(groups), 2):
        if _too_close(slot_rooms[groups[g1][0]], slot_rooms[groups[g2][0]], gap_min):
            out.append(groups[g1] + groups[g2])
    return out


def _greedy(problem: ProctorProblem, rng: random.Random) -> list[list[int]]:
    """Gán tham lam theo thứ tự thời gian, người ít việc trước (hòa thì ngẫu nhiên theo seed).

    Chỉ dùng làm gợi ý (và phương án dự phòng đã kiểm); phòng-ca nào không đủ người thì để trống cho CP-SAT.
    """
    P, K = problem.proctors, problem.slot_rooms
    load = [0] * len(P)
    per_day: dict[tuple[int, str], list[int]] = defaultdict(list)
    chosen: list[list[int]] = [[] for _ in K]
    for ki in sorted(range(len(K)), key=lambda i: (K[i].day, K[i].start_min, K[i].room_id)):
        k = K[ki]
        ok = [
            pi
            for pi, p in enumerate(P)
            if k.slot_id not in p.unavailable_slots
            and _coi(p, k) is None
            and len(per_day[pi, k.day]) < p.max_per_day
            and not any(
                _overlap(K[kj], k) or _too_close(K[kj], k, problem.building_gap_min)
                for kj in per_day[pi, k.day]
            )
        ]
        order = sorted(ok, key=lambda pi: (load[pi], rng.random()))
        lead = next((pi for pi in order if P[pi].can_lead), None)
        if lead is None:
            continue
        team = [lead, *[pi for pi in order if pi != lead][: k.required - 1]]
        if len(team) < k.required:
            continue
        for pi in team:
            load[pi] += 1
            per_day[pi, k.day].append(ki)
        chosen[ki] = team
    return chosen


def spread_lower_bound(problem: ProctorProblem) -> int:
    """Cận dưới của (tải lớn nhất − tải nhỏ nhất): tổng nhu cầu không chia hết cho số người ⇒ không thể bằng nhau."""
    n = len(problem.proctors)
    need = sum(k.required for k in problem.slot_rooms)
    return 0 if n == 0 or need % n == 0 else 1


def _rebalance(problem: ProctorProblem, chosen: list[list[int]]) -> list[list[int]]:
    """Tìm kiếm cục bộ: chuyển một lượt coi từ người tải cao nhất sang người tải thấp hơn ít nhất 2 đơn vị
    khi việc thay thế không vi phạm ràng buộc cứng nào (lịch bận, xung đột lợi ích, trùng giờ, đổi tòa, tải/ngày,
    điều kiện giám thị 1, lặp cặp). Mỗi bước giữ nguyên tính hợp lệ ⇒ chỉ làm lời giải tốt lên."""
    P, K = problem.proctors, problem.slot_rooms
    if not P:
        return chosen
    chosen = [list(t) for t in chosen]
    load = [0] * len(P)
    mine: dict[int, set[int]] = defaultdict(set)
    pairs: Counter[tuple[int, int]] = Counter()
    for ki, team in enumerate(chosen):
        for pi in team:
            load[pi] += 1
            mine[pi].add(ki)
        for pair in combinations(sorted(team), 2):
            pairs[pair] += 1
    lb = spread_lower_bound(problem)

    def can_take(pl: int, ki: int, leaving: int) -> bool:
        k, p, team = K[ki], P[pl], chosen[ki]
        if pl in team or k.slot_id in p.unavailable_slots or _coi(p, k):
            return False
        same_day = [kj for kj in mine[pl] if K[kj].day == k.day]
        if len(same_day) >= p.max_per_day:
            return False
        if any(
            _overlap(K[kj], k) or _too_close(K[kj], k, problem.building_gap_min) for kj in same_day
        ):
            return False
        rest = [pi for pi in team if pi != leaving]
        if not p.can_lead and not any(P[pi].can_lead for pi in rest):
            return False
        return all(pairs[min(pl, o), max(pl, o)] < problem.max_pair_repeats for o in rest)

    # Chênh ≤ 1 thì không bước chuyển nào giảm được nữa (và nếu tổng chia hết thì chênh 1 là không thể xảy ra)
    for _ in range(
        4 * sum(len(t) for t in chosen)
    ):  # chặn trên (mỗi bước giảm tổng bình phương tải ≥ 2)
        hi, lo = max(load), min(load)
        if hi - lo <= max(lb, 1):
            break
        moved = False
        for ph in sorted((pi for pi in range(len(P)) if load[pi] == hi), key=lambda pi: P[pi].id):
            for ki in sorted(mine[ph]):
                for pl in sorted(range(len(P)), key=lambda pi: (load[pi], P[pi].id)):
                    if load[pl] > hi - 2:
                        break
                    if not can_take(pl, ki, ph):
                        continue
                    rest = [pi for pi in chosen[ki] if pi != ph]
                    for o in rest:
                        pairs[min(ph, o), max(ph, o)] -= 1
                        pairs[min(pl, o), max(pl, o)] += 1
                    chosen[ki] = [*rest, pl]
                    mine[ph].discard(ki)
                    mine[pl].add(ki)
                    load[ph] -= 1
                    load[pl] += 1
                    moved = True
                    break
                if moved:
                    break
            if moved:
                break
        if not moved:
            break
    return chosen


def hard_violations(problem: ProctorProblem, chosen: list[list[int]]) -> list[str]:
    """Bộ kiểm ràng buộc cứng độc lập với mô hình CP-SAT (dùng cho phương án dự phòng và kiểm thử)."""
    P, K = problem.proctors, problem.slot_rooms
    errs: list[str] = []
    mine: dict[int, list[int]] = defaultdict(list)
    pairs: Counter[tuple[int, int]] = Counter()
    for ki, team in enumerate(chosen):
        k = K[ki]
        if len(team) != k.required:
            errs.append(f"{k.key}: {len(team)}/{k.required} giám thị")
        if team and not any(P[pi].can_lead for pi in team):
            errs.append(f"{k.key}: không ai đủ điều kiện giám thị 1")
        for pi in team:
            if k.slot_id in P[pi].unavailable_slots or _coi(P[pi], k):
                errs.append(f"{k.key}: {P[pi].id} bận hoặc xung đột lợi ích")
            mine[pi].append(ki)
        for p1, p2 in combinations(sorted(team), 2):
            pairs[p1, p2] += 1
    for pi, ks in mine.items():
        per_day = Counter(K[ki].day for ki in ks)
        if any(v > P[pi].max_per_day for v in per_day.values()):
            errs.append(f"{P[pi].id}: vượt tải tối đa mỗi ngày")
        for x, y in combinations(ks, 2):
            if _overlap(K[x], K[y]) or _too_close(K[x], K[y], problem.building_gap_min):
                errs.append(
                    f"{P[pi].id}: {K[x].key} và {K[y].key} trùng giờ hoặc quá sát khi đổi tòa"
                )
    errs += [
        f"{P[p1].id} + {P[p2].id} coi chung {n} lần"
        for (p1, p2), n in pairs.items()
        if n > problem.max_pair_repeats
    ]
    return errs


def _spread(problem: ProctorProblem, chosen: list[list[int]]) -> int:
    load = Counter(pi for team in chosen for pi in team)
    values = [load.get(pi, 0) for pi in range(len(problem.proctors))]
    return max(values, default=0) - min(values, default=0)


def _solution(
    problem: ProctorProblem, chosen: list[list[int]], status: str, t0: float, notes: list[str]
) -> ProctorSolution:
    P, K = problem.proctors, problem.slot_rooms
    loads = [0] * len(P)
    for team in chosen:
        for pi in team:
            loads[pi] += 1
    assignments: list[tuple[str, str, str, str]] = []
    for ki, k in enumerate(K):
        team = sorted(chosen[ki], key=lambda pi: (not P[pi].can_lead, loads[pi], P[pi].id))
        for rank, pi in enumerate(team):
            assignments.append((k.slot_id, k.room_id, P[pi].id, "GT1" if rank == 0 else "GT2"))
    load_map = {P[pi].id: loads[pi] for pi in range(len(P))}
    return ProctorSolution(
        status,
        assignments,
        load_map,
        max(load_map.values(), default=0) - min(load_map.values(), default=0),
        [],
        time.perf_counter() - t0,
        notes,
    )


class _Model:
    """Mô hình CP-SAT của bài toán.

    `explain=False` (pha giải): mọi nhóm ràng buộc là cứng ⇒ presolve rút gọn mạnh, gợi ý được dùng ngay.
    `explain=True` (chỉ khi vô nghiệm): mỗi nhóm gắn một biến giả định ⇒ CP-SAT chỉ ra tập gây mâu thuẫn.
    """

    def __init__(self, problem: ProctorProblem, explain: bool) -> None:
        self.problem, self.explain = problem, explain
        P, K = problem.proctors, problem.slot_rooms
        self.nP, self.nK = nP, nK = len(P), len(K)
        m = self.m = cp_model.CpModel()
        a = self.a = {
            (pi, ki): m.new_bool_var(f"a_{pi}_{ki}") for pi in range(nP) for ki in range(nK)
        }
        self.assumptions: dict[int, str] = {}
        self.cut_pairs: set[tuple[int, int]] = set()
        self.zs: list[tuple[int, int, int, cp_model.IntVar]] = []  # (p1, p2, phòng-ca, z)

        coi_lit = self.enforce(
            "Quy tắc xung đột lợi ích (không coi thi môn mình dạy/lớp mình chủ nhiệm/có người thân)"
        )
        avail_lit = self.enforce("Lịch bận của giám thị")
        self.gap_lit = self.enforce(
            f"Khoảng nghỉ ≥ {problem.building_gap_min} phút khi đổi tòa nhà"
        )
        self.pair_lit = self.enforce(
            f"Một cặp giám thị không coi chung quá {problem.max_pair_repeats} lần"
        )

        for pi, p in enumerate(P):
            for ki, k in enumerate(K):
                if _coi(p, k):
                    self.add(a[pi, ki] == 0, coi_lit)
                if k.slot_id in p.unavailable_slots:
                    self.add(a[pi, ki] == 0, avail_lit)

        for ki, k in enumerate(K):
            lit = self.enforce(
                f"Phòng-ca {k.label or k.key} cần {k.required} giám thị (≥1 người làm giám thị 1)"
            )
            self.add(sum(a[pi, ki] for pi in range(nP)) == k.required, lit)
            self.add(sum(a[pi, ki] for pi, p in enumerate(P) if p.can_lead) >= 1, lit)

        # (2) không ở hai nơi cùng lúc — ràng buộc vật lý, luôn cứng (AtMostOne trên nhóm cùng thời điểm)
        for clique in time_cliques(K):
            for pi in range(nP):
                m.add_at_most_one(a[pi, ki] for ki in clique)

        # (4) tải tối đa mỗi ngày
        by_day_idx: dict[str, list[int]] = defaultdict(list)
        for ki, k in enumerate(K):
            by_day_idx[k.day].append(ki)
        for pi, p in enumerate(P):
            for d, idx in sorted(by_day_idx.items()):
                lit = self.enforce(f"Tải tối đa {p.max_per_day} ca/ngày của {p.name} ngày {d}")
                self.add(sum(a[pi, ki] for ki in idx) <= p.max_per_day, lit)

        # (5) khoảng nghỉ khi đổi tòa nhà
        for grp in gap_groups(K, problem.building_gap_min):
            for pi in range(nP):
                self.add(sum(a[pi, ki] for ki in grp) <= 1, self.gap_lit)

        # (6) hạn chế cặp lặp lại: thêm ngay khi ít người, đông người thì thêm dần (xem solve_proctors)
        self.pair_rule = nK > problem.max_pair_repeats and nP >= 2
        self.eager_pairs = nP <= problem.eager_pairs_max_proctors
        if self.pair_rule and self.eager_pairs:
            for p1, p2 in combinations(range(nP), 2):
                self.add_pair(p1, p2)

        loads = self.loads = [m.new_int_var(0, nK, f"load_{pi}") for pi in range(nP)]
        for pi in range(nP):
            m.add(loads[pi] == sum(a[pi, ki] for ki in range(nK)))
        hi, lo = self.hi, self.lo = m.new_int_var(0, nK, "hi"), m.new_int_var(0, nK, "lo")
        m.add_max_equality(hi, loads)
        m.add_min_equality(lo, loads)
        # Chỉ cân bằng tải: phá đối xứng/ngẫu nhiên hóa nằm ở lời giải gợi ý theo seed (rẻ hơn nhiều so với
        # một số hạng nhiễu trên mọi biến — ở 3.000 thí sinh là 307 nghìn hạng tử, presolve chiếm hết thời gian)
        m.minimize(hi - lo)
        if explain:
            m.add_assumptions([m.get_bool_var_from_proto_index(i) for i in self.assumptions])

    def enforce(self, label: str) -> cp_model.IntVar | None:
        if not self.explain:
            return None
        lit = self.m.new_bool_var(f"en_{len(self.assumptions)}")
        self.assumptions[lit.index] = label
        return lit

    def add(self, expr: Any, lit: cp_model.IntVar | None) -> None:
        ct = self.m.add(expr)
        if lit is not None:
            ct.only_enforce_if(lit)

    def add_pair(self, p1: int, p2: int) -> None:
        """z ≥ a1 ∧ a2 là đủ cho giới hạn trên (z chỉ xuất hiện trong tổng ≤ N)."""
        together = []
        for ki in range(self.nK):
            z = self.m.new_bool_var(f"z_{p1}_{p2}_{ki}")
            self.m.add_bool_or([self.a[p1, ki].Not(), self.a[p2, ki].Not(), z])
            together.append(z)
            self.zs.append((p1, p2, ki, z))
        self.add(sum(together) <= self.problem.max_pair_repeats, self.pair_lit)
        self.cut_pairs.add((p1, p2))

    def hint(self, chosen: list[list[int]]) -> None:
        """Gợi ý ĐẦY ĐỦ mọi biến (gán, tải, cực trị tải, cặp) — CP-SAT 1 luồng chỉ dùng ngay gợi ý trọn vẹn."""
        self.m.clear_hints()  # type: ignore[no-untyped-call]  # stub OR-Tools thiếu kiểu
        sel = {(pi, ki) for ki, team in enumerate(chosen) for pi in team}
        for key, var in self.a.items():
            self.m.add_hint(var, key in sel)
        load = [0] * self.nP
        for pi, _ki in sel:
            load[pi] += 1
        for pi, var in enumerate(self.loads):
            self.m.add_hint(var, load[pi])
        self.m.add_hint(self.hi, max(load, default=0))
        self.m.add_hint(self.lo, min(load, default=0))
        for p1, p2, ki, z in self.zs:
            self.m.add_hint(z, (p1, ki) in sel and (p2, ki) in sel)

    def chosen(self, solver: cp_model.CpSolver) -> list[list[int]]:
        return [
            [pi for pi in range(self.nP) if solver.value(self.a[pi, ki])] for ki in range(self.nK)
        ]


def _explain(problem: ProctorProblem, t0: float) -> ProctorSolution:
    """Dựng lại mô hình có biến giả định (1 luồng ⇒ tập mâu thuẫn ổn định) để nói vì sao vô nghiệm."""
    model = _Model(problem, explain=True)
    solver = cp_model.CpSolver()
    solver.parameters.random_seed = problem.seed
    solver.parameters.num_workers = 1
    solver.parameters.max_time_in_seconds = max(5.0, problem.time_limit_s)
    status = solver.solve(model.m)
    need = sum(k.required for k in problem.slot_rooms)
    reasons = [
        f"Không thể phân công: tổng nhu cầu {need} lượt, có {len(problem.proctors)} giám thị."
    ]
    core = (
        [
            model.assumptions[i]
            for i in solver.sufficient_assumptions_for_infeasibility()
            if i in model.assumptions
        ]
        if status == cp_model.INFEASIBLE
        else []
    )
    if (
        status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
        and model.pair_rule
        and not model.eager_pairs
    ):
        # Mô hình giải thích không chứa ràng buộc lặp cặp (đông người ⇒ chỉ thêm lười) mà lại khả thi
        # ⇒ chính quy tắc lặp cặp gây vô nghiệm.
        core = [f"Một cặp giám thị không coi chung quá {problem.max_pair_repeats} lần"]
    reasons += [f"Mâu thuẫn giữa các ràng buộc: {r}" for r in core] or [
        "Không xác định được tập mâu thuẫn tối thiểu"
    ]
    return ProctorSolution("INFEASIBLE", reasons=reasons, solve_time_s=time.perf_counter() - t0)


def solve_proctors(problem: ProctorProblem) -> ProctorSolution:
    t0 = time.perf_counter()
    notes: list[str] = []
    greedy = _rebalance(problem, _greedy(problem, random.Random(problem.seed)))  # seed ⇒ tái lập
    lb = spread_lower_bound(problem)
    if not hard_violations(problem, greedy):
        spread = _spread(problem, greedy)
        if spread <= lb:  # đạt cận dưới ⇒ tối ưu đã chứng minh, khỏi cần CP-SAT
            notes.append(f"Tham lam + cân bằng cục bộ đạt cận dưới độ chênh tải ({lb}) ⇒ tối ưu")
            return _solution(problem, greedy, "OPTIMAL", t0, notes)
    model = _Model(problem, explain=False)
    model.hint(greedy)
    solver = cp_model.CpSolver()
    solver.parameters.random_seed = problem.seed
    big = len(problem.proctors) * len(problem.slot_rooms) > LIGHT_PRESOLVE_VARS
    solver.parameters.num_workers = problem.num_workers or min(8, os.cpu_count() or 1)
    if big:
        # Mô hình lớn: presolve đầy đủ (đối xứng, thăm dò, chồng lấp ma trận) tốn hơn 10 s ở 3.000 thí sinh
        # mà gần như không rút gọn được gì ⇒ để thời gian cho tìm kiếm cải thiện từ lời giải gợi ý.
        solver.parameters.symmetry_level = 0
        solver.parameters.cp_model_probing_level = 0
        solver.parameters.find_big_linear_overlap = False
    rounds = 0
    chosen: list[list[int]] = []
    while True:
        solver.parameters.max_time_in_seconds = max(
            0.5, problem.time_limit_s - (time.perf_counter() - t0)
        )
        status = solver.solve(model.m)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            break
        chosen = model.chosen(solver)
        if not model.pair_rule or model.eager_pairs:
            break
        counts: Counter[tuple[int, int]] = Counter(
            pair for team in chosen for pair in combinations(sorted(team), 2)
        )
        excess = sorted(pair for pair, n in counts.items() if n > problem.max_pair_repeats)
        if not excess:
            if rounds:
                notes.append(
                    f"Ràng buộc lặp cặp thêm dần: {rounds} vòng, "
                    f"{len(model.cut_pairs)} cặp được ràng buộc"
                )
            break
        if rounds >= MAX_PAIR_ROUNDS or time.perf_counter() - t0 >= problem.time_limit_s:
            status = cp_model.UNKNOWN
            break
        for p1, p2 in excess:
            model.add_pair(p1, p2)
        model.hint(chosen)
        rounds += 1

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        # Tối ưu của bài toán nới (thiếu một số cặp) mà thỏa mọi cặp ⇒ cũng tối ưu cho bài toán đầy đủ
        label = "OPTIMAL" if status == cp_model.OPTIMAL else "FEASIBLE"
        return _solution(problem, chosen, label, t0, notes)
    if status == cp_model.INFEASIBLE:
        return _explain(problem, t0)
    if not hard_violations(problem, greedy):
        notes.append(
            "CP-SAT hết thời gian trước khi cải thiện; dùng lời giải tham lam đã kiểm hợp lệ"
        )
        return _solution(problem, greedy, "FEASIBLE", t0, notes)
    return ProctorSolution(
        "UNKNOWN",
        reasons=["Hết thời gian giải — tăng time_limit hoặc giảm quy mô"],
        solve_time_s=time.perf_counter() - t0,
    )


def by_day(slot_rooms: list[SlotRoom]) -> dict[str, list[SlotRoom]]:
    out: dict[str, list[SlotRoom]] = defaultdict(list)
    for k in slot_rooms:
        out[k.day].append(k)
    return out
