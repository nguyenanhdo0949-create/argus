import random
from collections import Counter

from argus_optimizer import ProctorProblem, ProctorSpec, SlotRoom, solve_proctors


def slot(slot_id: str, room: str, start: int, end: int, **kw: object) -> SlotRoom:
    return SlotRoom(
        slot_id=slot_id,
        room_id=room,
        day="2026-12-15",
        start_min=start,
        end_min=end,
        label=f"{slot_id}-{room}",
        **kw,
    )  # type: ignore[arg-type]


def test_basic_assignment_is_fair_and_respects_conflicts() -> None:
    proctors = [
        ProctorSpec(f"P{i}", f"GV {i}", subjects=frozenset({"Toán"}) if i == 0 else frozenset())
        for i in range(8)
    ]
    rooms = [
        slot("S1", "A101", 450, 540, subject="Toán"),
        slot("S1", "A102", 450, 540, subject="Toán"),
        slot("S2", "A101", 600, 690, subject="Văn"),
        slot("S2", "A102", 600, 690, subject="Văn"),
    ]
    sol = solve_proctors(ProctorProblem(proctors, rooms, seed=1))
    assert sol.status in {"OPTIMAL", "FEASIBLE"}
    assert len(sol.assignments) == 8
    # Giáo viên dạy Toán không được coi ca thi Toán
    assert all(not (p == "P0" and s == "S1") for s, _, p, _ in sol.assignments)
    # Không ai ở hai phòng cùng một ca
    seen = {(s, p) for s, _, p, _ in sol.assignments}
    assert len(seen) == len(sol.assignments)
    assert sol.load_spread <= 1
    for s, r in {(s, r) for s, r, _, _ in sol.assignments}:
        duties = [d for s2, r2, _, d in sol.assignments if (s2, r2) == (s, r)]
        assert duties.count("GT1") == 1


def test_infeasible_explains_shortage() -> None:
    proctors = [ProctorSpec("P1", "GV 1"), ProctorSpec("P2", "GV 2"), ProctorSpec("P3", "GV 3")]
    rooms = [slot("S1", "A101", 450, 540), slot("S1", "A102", 450, 540)]  # cần 4 người cùng lúc
    sol = solve_proctors(ProctorProblem(proctors, rooms, seed=2))
    assert sol.status == "INFEASIBLE"
    joined = " ".join(sol.reasons)
    assert "cần 2 giám thị" in joined


def test_infeasible_due_to_conflict_of_interest_is_named() -> None:
    proctors = [ProctorSpec(f"P{i}", f"GV {i}", subjects=frozenset({"Lý"})) for i in range(2)] + [
        ProctorSpec("P9", "GV 9")
    ]
    rooms = [slot("S1", "B201", 450, 540, subject="Lý")]
    sol = solve_proctors(ProctorProblem(proctors, rooms, seed=3))
    assert sol.status == "INFEASIBLE"
    assert any("xung đột lợi ích" in r for r in sol.reasons)


# ── Mô hình gọn cho kỳ thi lớn ──────────────────────────────────────────────


def _teams(sol, prob: ProctorProblem) -> list[list[int]]:  # type: ignore[no-untyped-def]
    idx = {p.id: i for i, p in enumerate(prob.proctors)}
    pos = {k.key: i for i, k in enumerate(prob.slot_rooms)}
    teams: list[list[int]] = [[] for _ in prob.slot_rooms]
    for s, r, pid, _ in sol.assignments:
        teams[pos[f"{s}/{r}"]].append(idx[pid])
    return teams


def test_time_cliques_cover_every_overlapping_pair_and_nothing_else() -> None:
    from argus_optimizer.proctors import _overlap, time_cliques

    rng = random.Random(7)
    for _ in range(200):
        ks = []
        for i in range(rng.randint(2, 14)):
            start = rng.randrange(0, 600, 15)
            ks.append(slot(f"S{i}", f"R{i}", start, start + rng.choice([30, 60, 90, 150])))
        ks = [
            SlotRoom(k.slot_id, k.room_id, rng.choice(["d1", "d2"]), k.start_min, k.end_min)
            for k in ks
        ]
        cliques = [set(c) for c in time_cliques(ks)]
        for i in range(len(ks)):
            for j in range(i + 1, len(ks)):
                together = any(i in c and j in c for c in cliques)
                assert together == _overlap(ks[i], ks[j]), (ks[i], ks[j])


def test_lazy_pair_constraints_hold_when_added_on_demand() -> None:
    from argus_optimizer.proctors import hard_violations

    # 6 người, 6 ca liên tiếp ⇒ nếu không ràng buộc, CP-SAT dễ ghép lặp một cặp nhiều lần
    proctors = [ProctorSpec(f"P{i}", f"GV {i}", max_per_day=6) for i in range(6)]
    rooms = [slot(f"S{t}", "A101", 420 + 100 * t, 510 + 100 * t) for t in range(6)]
    prob = ProctorProblem(
        proctors, rooms, max_pair_repeats=1, seed=4, eager_pairs_max_proctors=0, time_limit_s=20
    )
    sol = solve_proctors(prob)
    assert sol.status in {"OPTIMAL", "FEASIBLE"}
    assert hard_violations(prob, _teams(sol, prob)) == []
    pairs = Counter(
        tuple(sorted(p for s2, _, p, _ in sol.assignments if s2 == s))
        for s in {s for s, _, _, _ in sol.assignments}
    )
    assert max(pairs.values()) <= 1


def test_greedy_hint_is_valid_on_easy_instance() -> None:
    from argus_optimizer.proctors import _greedy, hard_violations

    proctors = [ProctorSpec(f"P{i}", f"GV {i}", can_lead=i % 3 != 0) for i in range(30)]
    rooms = [
        slot(f"S{t}", f"R{r}", 450 + 240 * t, 600 + 240 * t, building="A" if r < 3 else "B")
        for t in range(2)
        for r in range(6)
    ]
    prob = ProctorProblem(proctors, rooms, seed=5)
    chosen = _greedy(prob, random.Random(5))
    assert all(len(t) == 2 for t in chosen)
    assert hard_violations(prob, chosen) == []


def test_hard_violations_reports_each_broken_rule() -> None:
    from argus_optimizer.proctors import hard_violations

    proctors = [
        ProctorSpec("P0", "GV 0", subjects=frozenset({"Toán"})),
        ProctorSpec("P1", "GV 1", can_lead=False, max_per_day=1),
        ProctorSpec("P2", "GV 2", can_lead=False),
    ]
    rooms = [
        slot("S1", "A101", 450, 540, subject="Toán", building="A"),
        slot("S1", "B101", 450, 540, building="B"),
        slot("S2", "B102", 550, 640, building="B"),
    ]
    prob = ProctorProblem(proctors, rooms, max_pair_repeats=1, building_gap_min=30)
    errs = hard_violations(prob, [[0, 1], [1, 2], [1, 2]])
    text = " | ".join(errs)
    assert "xung đột lợi ích" in text  # P0 dạy Toán
    assert "không ai đủ điều kiện giám thị 1" in text  # B101, B102
    assert "vượt tải" in text  # P1 tối đa 1 ca/ngày
    assert "trùng giờ" in text  # P1 ở A101 và B101 cùng ca
    assert "coi chung 2 lần" in text  # P1 + P2


def test_large_exam_is_solved_with_compact_model() -> None:
    """Quy mô vài trăm phòng-ca từng không ra lời giải với mô hình theo cặp — nay phải ra nhanh và hợp lệ."""
    from argus_optimizer.proctors import hard_violations

    rng = random.Random(11)
    rooms = [
        slot(
            f"N{d}-{s}",
            f"P{r:03d}",
            450 + 390 * s,
            600 + 390 * s,
            building="A" if r < 30 else "B",
            subject=["Toán", "Văn", "Anh"][(d + s) % 3],
        )
        for d in range(2)
        for s in range(2)
        for r in range(60)
    ]
    rooms = [
        SlotRoom(
            k.slot_id,
            k.room_id,
            f"d{k.slot_id[1]}",
            k.start_min,
            k.end_min,
            k.building,
            k.subject,
            required=2,
            label=k.label,
        )
        for k in rooms
    ]
    proctors = [
        ProctorSpec(
            f"GV{i:03d}",
            f"Giáo viên {i}",
            can_lead=rng.random() < 0.8,
            subjects=frozenset({rng.choice(["Toán", "Văn", "Anh"])})
            if rng.random() < 0.25
            else frozenset(),
            max_per_day=2,
        )
        for i in range(170)
    ]
    prob = ProctorProblem(proctors, rooms, seed=11, time_limit_s=5)
    sol = solve_proctors(prob)
    assert sol.status in {"OPTIMAL", "FEASIBLE"}, sol.reasons
    assert hard_violations(prob, _teams(sol, prob)) == []
    assert sol.load_spread <= 2


def test_cp_sat_path_still_solves_without_any_hint(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Khi lời giải tham lam không giúp được gì (ở đây: ép rỗng), CP-SAT vẫn phải tự tìm lời giải hợp lệ."""
    from argus_optimizer import proctors as pr

    monkeypatch.setattr(pr, "_greedy", lambda problem, rng: [[] for _ in problem.slot_rooms])
    proctors = [
        ProctorSpec(
            f"P{i}",
            f"GV {i}",
            can_lead=i < 3,
            subjects=frozenset({"Toán"}) if i == 4 else frozenset(),
        )
        for i in range(9)
    ]
    rooms = [
        slot(
            f"S{t}",
            f"R{r}",
            450 + 120 * t,
            540 + 120 * t,
            subject="Toán" if t == 0 else "Văn",
            building="A" if r == 0 else "B",
        )
        for t in range(3)
        for r in range(2)
    ]
    prob = ProctorProblem(proctors, rooms, seed=9, time_limit_s=10)
    sol = solve_proctors(prob)
    assert sol.status in {"OPTIMAL", "FEASIBLE"}
    assert not any("tham lam" in n for n in sol.notes)  # lời giải đến từ CP-SAT
    assert pr.hard_violations(prob, _teams(sol, prob)) == []


def test_lower_bound_shortcut_is_reported_as_optimal() -> None:
    from argus_optimizer.proctors import spread_lower_bound

    proctors = [ProctorSpec(f"P{i}", f"GV {i}") for i in range(6)]
    rooms = [
        slot(f"S{t}", f"R{r}", 450 + 200 * t, 540 + 200 * t) for t in range(3) for r in range(2)
    ]
    prob = ProctorProblem(proctors, rooms, seed=1)
    assert spread_lower_bound(prob) == 0  # 12 lượt / 6 người
    sol = solve_proctors(prob)
    assert sol.status == "OPTIMAL" and sol.load_spread == 0


def test_pair_rule_named_when_it_alone_makes_lazy_model_infeasible() -> None:
    # 3 người, 4 ca, mỗi ca cần 2 ⇒ mọi cặp phải coi chung ≥ 2 lần; giới hạn 1 lần ⇒ vô nghiệm vì quy tắc lặp cặp
    proctors = [ProctorSpec(f"P{i}", f"GV {i}", max_per_day=4) for i in range(3)]
    rooms = [slot(f"S{t}", "A101", 420 + 100 * t, 510 + 100 * t) for t in range(4)]
    prob = ProctorProblem(
        proctors, rooms, max_pair_repeats=1, seed=3, eager_pairs_max_proctors=0, time_limit_s=10
    )
    sol = solve_proctors(prob)
    assert sol.status == "INFEASIBLE"
    assert any("coi chung quá 1 lần" in r for r in sol.reasons), sol.reasons
