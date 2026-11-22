"""Kiểm thử thuộc tính (Hypothesis) cho các bài toán tối ưu P5.1/P5.2.

Thay vì vài ví dụ chọn tay, sinh ngẫu nhiên hàng trăm bài toán nhỏ và kiểm tra BẤT BIẾN: mọi lời giải
bộ giải trả về đều thỏa ràng buộc cứng (kiểm bằng bộ kiểm độc lập, không dùng lại mô hình CP-SAT);
vô nghiệm thì phải kèm giải thích; bài toán dư tài nguyên thì không được báo vô nghiệm.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from argus_optimizer import (
    CandidateSpec,
    ProctorProblem,
    ProctorSpec,
    RoomCapacity,
    SeatingProblem,
    SeatSpec,
    SlotRoom,
    check_solution,
    distribute_to_rooms,
    solve_proctors,
    solve_seating,
)
from hypothesis import HealthCheck, assume, event, given, settings
from hypothesis import strategies as st

SLOW = settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
SUBJECTS = ["Toán", "Văn", "Anh"]


# ── Phân công giám thị ──
@st.composite
def proctor_problems(draw: st.DrawFn) -> ProctorProblem:
    n_slots = draw(st.integers(1, 3))
    slots = []
    for i in range(n_slots):
        start = draw(st.sampled_from([450, 480, 600, 780]))  # có thể chồng lấn nhau
        slots.append(
            (
                f"S{i}",
                start,
                start + draw(st.sampled_from([60, 90, 120])),
                draw(st.sampled_from(SUBJECTS)),
            )
        )
    rooms = []
    for sid, start, end, subject in slots:
        for r in range(draw(st.integers(1, 3))):
            rooms.append(
                SlotRoom(
                    slot_id=sid,
                    room_id=f"R{r}",
                    day="2026-12-15",
                    start_min=start,
                    end_min=end,
                    building=draw(st.sampled_from(["", "A", "B"])),
                    subject=subject,
                    groups=frozenset({f"L{r}"}),
                    required=draw(st.integers(1, 2)),
                    label=f"{sid}-R{r}",
                )
            )
    proctors = [
        ProctorSpec(
            f"P{i}",
            f"GV {i}",
            can_lead=draw(st.booleans()) or i == 0,
            unavailable_slots=frozenset(
                draw(st.lists(st.sampled_from([s[0] for s in slots]), max_size=1))
            ),
            subjects=frozenset(draw(st.lists(st.sampled_from(SUBJECTS), max_size=1))),
            homeroom_groups=frozenset(
                draw(st.lists(st.sampled_from(["L0", "L1", "L2"]), max_size=1))
            ),
            max_per_day=draw(st.integers(2, 3)),
        )
        for i in range(draw(st.integers(3, 12)))
    ]
    return ProctorProblem(
        proctors,
        rooms,
        max_pair_repeats=2,
        building_gap_min=30,
        seed=draw(st.integers(0, 999)),
        time_limit_s=5,
    )


def _overlap(a: SlotRoom, b: SlotRoom) -> bool:
    return a.day == b.day and a.start_min < b.end_min and b.start_min < a.end_min


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(proctor_problems())
def test_property_proctor_assignment_satisfies_hard_constraints(prob: ProctorProblem) -> None:
    sol = solve_proctors(prob)
    event(f"status={sol.status}")
    if sol.status == "INFEASIBLE":
        assert sol.reasons and "tổng nhu cầu" in sol.reasons[0]
        return
    assume(sol.status in {"OPTIMAL", "FEASIBLE"})
    P = {p.id: p for p in prob.proctors}
    K = {k.key: k for k in prob.slot_rooms}
    by_room: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for slot, room, pid, duty in sol.assignments:
        by_room[f"{slot}/{room}"].append((pid, duty))
    for key, k in K.items():
        staff = by_room[key]
        assert len(staff) == k.required, key  # đủ người
        assert [d for _, d in staff].count("GT1") == 1
        assert any(P[pid].can_lead for pid, _ in staff)  # ≥ 1 người đủ điều kiện giám thị 1
        for pid, _ in staff:
            p = P[pid]
            assert k.slot_id not in p.unavailable_slots  # lịch bận
            assert k.subject not in p.subjects  # không coi môn mình dạy
            assert not (p.homeroom_groups & k.groups)  # không coi lớp mình chủ nhiệm
    mine: dict[str, list[SlotRoom]] = defaultdict(list)
    for slot, room, pid, _ in sol.assignments:
        mine[pid].append(K[f"{slot}/{room}"])
    for pid, ks in mine.items():
        assert len(ks) <= P[pid].max_per_day
        assert sol.loads[pid] == len(ks)
        for i, a in enumerate(ks):
            for b in ks[i + 1 :]:
                assert not _overlap(a, b), (pid, a.key, b.key)  # không ở hai nơi cùng lúc
                if a.building and b.building and a.building != b.building:
                    gap = (
                        b.start_min - a.end_min
                        if a.end_min <= b.start_min
                        else a.start_min - b.end_min
                    )
                    assert gap >= prob.building_gap_min
    pairs = Counter()
    for staff in by_room.values():
        ids = sorted(pid for pid, _ in staff)
        for i, a in enumerate(ids):
            for b in ids[i + 1 :]:
                pairs[a, b] += 1
    assert all(v <= prob.max_pair_repeats for v in pairs.values())
    assert sol.load_spread == max(sol.loads.values()) - min(sol.loads.values())


@SLOW
@given(st.integers(1, 4), st.integers(1, 3), st.integers(0, 999))
def test_property_ample_proctors_never_infeasible(n_rooms: int, n_slots: int, seed: int) -> None:
    """Đủ người, không bận, không xung đột, các ca tách rời ⇒ luôn có nghiệm và tải chênh ≤ 1."""
    rooms = [
        SlotRoom(f"S{s}", f"R{r}", "2026-12-16", 420 + 150 * s, 510 + 150 * s, label=f"S{s}R{r}")
        for s in range(n_slots)
        for r in range(n_rooms)
    ]
    proctors = [ProctorSpec(f"P{i}", f"GV {i}", max_per_day=3) for i in range(2 * n_rooms + 2)]
    sol = solve_proctors(
        ProctorProblem(proctors, rooms, max_pair_repeats=3, seed=seed, time_limit_s=5)
    )
    assert sol.status in {"OPTIMAL", "FEASIBLE"}
    assert sol.load_spread <= 1


# ── Chia thí sinh vào phòng ──
@settings(max_examples=60, deadline=None)
@given(
    st.lists(
        st.tuples(st.sampled_from(["L1", "L2", "L3", None]), st.booleans()), min_size=1, max_size=60
    ),
    st.lists(st.tuples(st.integers(1, 40), st.integers(0, 3)), min_size=1, max_size=5),
    st.integers(0, 999),
)
def test_property_distribution_is_complete_and_respects_capacity(
    cands_raw: list[tuple[str | None, bool]], rooms_raw: list[tuple[int, int]], seed: int
) -> None:
    cands = [
        CandidateSpec(f"T{i}", group=g, needs_accessible=acc)
        for i, (g, acc) in enumerate(cands_raw)
    ]
    rooms = [RoomCapacity(f"R{i}", cap, min(acc, cap)) for i, (cap, acc) in enumerate(rooms_raw)]
    try:
        out = distribute_to_rooms(cands, rooms, seed=seed)
    except ValueError:
        # Chỉ được từ chối khi thật sự thiếu chỗ (tổng hoặc ghế hỗ trợ)
        need_acc = sum(c.needs_accessible for c in cands)
        assert (
            sum(r.capacity for r in rooms) < len(cands)
            or sum(r.accessible_capacity for r in rooms) < need_acc
        )
        return
    placed = [c.id for members in out.values() for c in members]
    assert sorted(placed) == sorted(c.id for c in cands)  # mỗi thí sinh đúng một phòng
    for r in rooms:
        members = out[r.room_id]
        assert len(members) <= r.capacity
        assert sum(c.needs_accessible for c in members) <= r.accessible_capacity


@settings(max_examples=60, deadline=None)
@given(
    st.lists(st.sampled_from(["L1", "L2", "L3"]), min_size=2, max_size=40),
    st.integers(2, 4),
    st.integers(0, 999),
)
def test_property_distribution_balances_groups_when_rooms_have_slack(
    groups: list[str], n_rooms: int, seed: int
) -> None:
    """Phòng đủ rộng ⇒ mỗi lớp chia đều giữa các phòng, chênh lệch ≤ 1 (khó thông đồng theo lớp)."""
    cands = [CandidateSpec(f"T{i}", group=g) for i, g in enumerate(groups)]
    rooms = [RoomCapacity(f"R{i}", len(cands)) for i in range(n_rooms)]
    out = distribute_to_rooms(cands, rooms, seed=seed)
    for g in set(groups):
        counts = [sum(1 for c in out[r.room_id] if c.group == g) for r in rooms]
        assert max(counts) - min(counts) <= 1, (g, counts)


# ── Xếp chỗ có cặp xung đột và ghế hỗ trợ ──
@SLOW
@given(st.data())
def test_property_seating_with_conflicts_and_accessibility(data: st.DataObject) -> None:
    rows, cols = data.draw(st.integers(3, 5)), data.draw(st.integers(3, 6))
    labels = [f"{chr(65 + r)}{c + 1}" for r in range(rows) for c in range(cols)]
    acc = set(data.draw(st.lists(st.sampled_from(labels), max_size=3, unique=True)))
    seats = [
        SeatSpec(f"{chr(65 + r)}{c + 1}", r, c, c * 1.2, r * 1.1, f"{chr(65 + r)}{c + 1}" in acc)
        for r in range(rows)
        for c in range(cols)
    ]
    n = data.draw(st.integers(2, max(2, (rows * cols * 2) // 3)))
    n_acc = data.draw(st.integers(0, len(acc)))
    cands = [
        CandidateSpec(f"T{i}", group=f"G{i % 3}", needs_accessible=i < n_acc) for i in range(n)
    ]
    ids = [c.id for c in cands]
    pairs = data.draw(
        st.lists(
            st.tuples(st.sampled_from(ids), st.sampled_from(ids)).filter(lambda p: p[0] != p[1]),
            max_size=3,
        )
    )
    prob = SeatingProblem(
        seats,
        cands,
        ["101", "102", "103", "104"],
        conflict_pairs=pairs,
        min_conflict_distance=2.5,
        seed=data.draw(st.integers(0, 999)),
        time_limit_s=5,
    )
    sol = solve_seating(prob)
    event(f"status={sol.status}")
    if sol.status == "INFEASIBLE":
        assert sol.messages  # vô nghiệm phải có lời giải thích
        return
    assert check_solution(prob, sol) == []
