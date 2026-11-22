"""ARGUS optimizer — các bài toán nghiệp vụ nhiều ràng buộc giải bằng OR-Tools CP-SAT.

- seating:  xếp chỗ + phân bổ mã đề (Phần VI.4)
- rooms:    rải thí sinh vào nhiều phòng, tách nhóm (bước phân rã của VI.4)
- proctors: phân công giám thị + giải thích khi vô nghiệm (Phần VI.5)
"""

from argus_optimizer.proctors import (
    ProctorProblem,
    ProctorSolution,
    ProctorSpec,
    SlotRoom,
    solve_proctors,
)
from argus_optimizer.rooms import RoomCapacity, distribute_to_rooms
from argus_optimizer.seating import (
    CandidateSpec,
    SeatingProblem,
    SeatingSolution,
    SeatSpec,
    check_solution,
    neighbor_pairs,
    solve_seating,
)

__all__ = [
    "CandidateSpec",
    "ProctorProblem",
    "ProctorSolution",
    "ProctorSpec",
    "RoomCapacity",
    "SeatSpec",
    "SeatingProblem",
    "SeatingSolution",
    "SlotRoom",
    "check_solution",
    "distribute_to_rooms",
    "neighbor_pairs",
    "solve_proctors",
    "solve_seating",
]
