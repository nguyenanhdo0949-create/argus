"""Bước phân rã: rải thí sinh vào nhiều phòng sao cho mỗi nhóm/lớp bị tách đều (Phần VI.4).

Thuật toán xen kẽ theo nhóm (round-robin) + chọn phòng còn trống nhiều nhất theo tỉ lệ → các
thành viên cùng nhóm phân tán đều, sĩ số cân bằng theo sức chứa. Độ phức tạp O(n · r).
"""

from __future__ import annotations

import random
from collections import defaultdict
from dataclasses import dataclass

from argus_optimizer.seating import CandidateSpec


@dataclass(frozen=True)
class RoomCapacity:
    room_id: str
    capacity: int
    accessible_capacity: int = 0


def distribute_to_rooms(
    candidates: list[CandidateSpec], rooms: list[RoomCapacity], seed: int = 0
) -> dict[str, list[CandidateSpec]]:
    if sum(r.capacity for r in rooms) < len(candidates):
        raise ValueError("Tổng sức chứa các phòng nhỏ hơn số thí sinh")
    rng = random.Random(seed)
    groups: dict[str | None, list[CandidateSpec]] = defaultdict(list)
    for c in candidates:
        groups[c.group].append(c)
    for members in groups.values():
        rng.shuffle(members)
    interleaved: list[CandidateSpec] = []
    keys = sorted(groups, key=lambda k: (-len(groups[k]), str(k)))
    while any(groups[k] for k in keys):
        for k in keys:
            if groups[k]:
                interleaved.append(groups[k].pop())
    result: dict[str, list[CandidateSpec]] = {r.room_id: [] for r in rooms}
    acc_left = {r.room_id: r.accessible_capacity for r in rooms}
    # Ưu tiên xếp thí sinh cần hỗ trợ trước, vào phòng còn ghế hỗ trợ
    for c in sorted(interleaved, key=lambda c: not c.needs_accessible):
        options = [
            r
            for r in rooms
            if len(result[r.room_id]) < r.capacity
            and (not c.needs_accessible or acc_left[r.room_id] > 0)
        ]
        if not options:
            raise ValueError(f"Không còn phòng phù hợp cho thí sinh {c.id}")
        same_group = {
            r.room_id: sum(1 for x in result[r.room_id] if x.group == c.group and c.group)
            for r in options
        }
        best = min(
            options,
            key=lambda r: (same_group[r.room_id], len(result[r.room_id]) / r.capacity, r.room_id),
        )
        result[best.room_id].append(c)
        if c.needs_accessible:
            acc_left[best.room_id] -= 1
    return result
