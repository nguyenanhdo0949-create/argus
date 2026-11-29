from argus_optimizer import (
    CandidateSpec,
    RoomCapacity,
    SeatingProblem,
    SeatSpec,
    check_solution,
    distribute_to_rooms,
    neighbor_pairs,
    solve_seating,
)
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st


def grid(
    rows: int, cols: int, sx: float = 1.2, sy: float = 1.1, accessible: set[str] | None = None
) -> list[SeatSpec]:
    acc = accessible or set()
    return [
        SeatSpec(f"{chr(65 + r)}{c + 1}", r, c, c * sx, r * sy, f"{chr(65 + r)}{c + 1}" in acc)
        for r in range(rows)
        for c in range(cols)
    ]


def test_full_6x6_room_four_variants_is_conflict_free_and_balanced() -> None:
    seats = grid(6, 6)
    cands = [CandidateSpec(f"TS{i:02d}", group=f"L{i % 3}") for i in range(36)]
    prob = SeatingProblem(seats, cands, ["101", "102", "103", "104"], seed=7, time_limit_s=20)
    sol = solve_seating(prob)
    assert sol.status in {"OPTIMAL", "FEASIBLE"}
    assert check_solution(prob, sol) == []
    assert sol.variant_conflicts == 0
    assert max(sol.balance.values()) - min(sol.balance.values()) <= 1


def test_king_graph_center_makes_3x3_unbalanceable_but_still_valid() -> None:
    # Ghế giữa kề cả 8 ghế → mã đề của nó xuất hiện đúng 1 lần → không thể chia đều (đã chứng minh)
    seats = grid(3, 3)
    cands = [CandidateSpec(f"T{i}") for i in range(9)]
    prob = SeatingProblem(seats, cands, ["A", "B", "C", "D"], seed=1)
    sol = solve_seating(prob)
    assert check_solution(prob, sol) == []
    assert min(sol.balance.values()) == 1


def test_diagonals_are_neighbors_with_default_spacing() -> None:
    seats = grid(2, 2)
    assert len(neighbor_pairs(seats, 1.75)) == 6  # đồ thị đầy đủ K4


def test_two_variants_cannot_separate_diagonals_and_warns() -> None:
    seats = grid(4, 4)
    prob = SeatingProblem(seats, [CandidateSpec(f"T{i}") for i in range(16)], ["A", "B"], seed=3)
    sol = solve_seating(prob)
    assert any("≥ 4 mã đề" in m for m in sol.messages)


def test_conflict_pairs_kept_apart_and_accessibility_respected() -> None:
    seats = grid(5, 6, accessible={"A1", "A2"})
    cands = [CandidateSpec(f"T{i}") for i in range(20)] + [
        CandidateSpec("ACC", needs_accessible=True)
    ]
    prob = SeatingProblem(
        seats,
        cands,
        ["1", "2", "3", "4"],
        conflict_pairs=[("T1", "T2"), ("T3", "T4")],
        min_conflict_distance=3.0,
        seed=5,
    )
    sol = solve_seating(prob)
    assert check_solution(prob, sol) == []
    assert sol.assignment["ACC"] in {"A1", "A2"}


def test_infeasible_when_not_enough_seats() -> None:
    prob = SeatingProblem(grid(2, 2), [CandidateSpec(f"T{i}") for i in range(5)], ["A"])
    sol = solve_seating(prob)
    assert sol.status == "INFEASIBLE"
    assert "Không đủ ghế" in sol.messages[0]


@settings(max_examples=12, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    st.integers(min_value=2, max_value=5),
    st.integers(min_value=2, max_value=6),
    st.integers(min_value=0, max_value=10_000),
    st.data(),
)
def test_property_any_solution_satisfies_hard_constraints(
    rows: int, cols: int, seed: int, data: st.DataObject
) -> None:
    seats = grid(rows, cols)
    n = data.draw(st.integers(min_value=1, max_value=rows * cols))
    groups = data.draw(st.integers(min_value=1, max_value=4))
    cands = [CandidateSpec(f"C{i}", group=f"G{i % groups}") for i in range(n)]
    prob = SeatingProblem(seats, cands, ["1", "2", "3", "4"], seed=seed, time_limit_s=5)
    sol = solve_seating(prob)
    assert sol.status in {"OPTIMAL", "FEASIBLE"}
    assert check_solution(prob, sol) == []


def test_distribution_spreads_groups_evenly() -> None:
    cands = [CandidateSpec(f"T{i}", group="L1" if i < 20 else "L2") for i in range(40)]
    rooms = [RoomCapacity("R1", 20), RoomCapacity("R2", 20)]
    out = distribute_to_rooms(cands, rooms, seed=1)
    for members in out.values():
        assert len(members) == 20
        assert sum(1 for c in members if c.group == "L1") == 10
