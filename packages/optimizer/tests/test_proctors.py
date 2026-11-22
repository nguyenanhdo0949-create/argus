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
