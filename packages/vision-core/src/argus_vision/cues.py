"""Tín hiệu hành vi theo từng ghế, từng khung hình (điểm 0..1) — Phần V.2.e của kế hoạch.

Nguyên tắc: tín hiệu là đặc trưng HÌNH HỌC GIẢI THÍCH ĐƯỢC (không hộp đen) để biên bản vụ việc
nêu rõ "vì sao" — vd "đầu quay 38° về phía ghế B4 trong 6,2 s". Hàm trả `None` khi không quan sát
được (không có người/không thấy mặt) — khác với 0.0 (quan sát được, không có dấu hiệu).

Quy ước hướng: trong hệ tọa độ ẢNH; Δyaw > 0 là quay về phía +x của ảnh (xem headpose.py).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from argus_contracts import Behavior, PolicyProfile

from argus_vision.headpose import HeadPose
from argus_vision.signals import Cue
from argus_vision.types import (
    L_EAR,
    L_EYE,
    L_SHOULDER,
    L_WRIST,
    NOSE,
    R_EAR,
    R_EYE,
    R_SHOULDER,
    R_WRIST,
    Box,
    Person,
)

#: Nhãn vật thể (đã ánh xạ về nghiệp vụ) → hành vi vi phạm khi KHÔNG nằm trong allowed_objects
OBJECT_BEHAVIOR: dict[str, Behavior] = {
    "phone": Behavior.V04_PHONE_USE,
    "tablet": Behavior.V04_PHONE_USE,
    "laptop": Behavior.V04_PHONE_USE,
    "screen": Behavior.V04_PHONE_USE,
    "calculator_programmable": Behavior.V04_PHONE_USE,
    "watch": Behavior.V05_WEARABLE,
    "smartwatch": Behavior.V05_WEARABLE,
    "smart_glasses": Behavior.V05_WEARABLE,
    "earphone": Behavior.V06_EARPIECE,
    "earbud": Behavior.V06_EARPIECE,
    "headphones": Behavior.V06_EARPIECE,
    "book": Behavior.V07_NOTES,
    "notes": Behavior.V07_NOTES,
    "paper_notes": Behavior.V07_NOTES,
    "cheat_sheet": Behavior.V07_NOTES,
}
INTEREST_LABELS = frozenset(OBJECT_BEHAVIOR)
#: Hai người gần hơn 1,8 × bề rộng vai không phải "hai thí sinh ở hai bàn" (vd giám thị đứng cạnh)
MIN_NEIGHBOR_SEP = 1.8
ARM_EXTENSION = 0.8
LOOK_YAW_DEG = 28.0
LOOK_SLOPE_DEG = 5.0
GAZE_GAIN_DEG = 25.0


def det_strength(score: float) -> float:
    """Ánh xạ độ tin cậy detector → độ mạnh tín hiệu (hiệu chỉnh lại bằng dữ liệu ở P4)."""
    return min(1.0, max(0.0, (score - 0.25) / 0.35))


def _sig(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


@dataclass(slots=True)
class ObjectHit:
    label: str
    score: float
    box: Box
    near_hands: bool
    held_up: bool


@dataclass
class SeatView:
    key: str
    label: str
    person: Person | None
    pose: HeadPose | None = None
    delta: tuple[float, float] | None = None
    shoulder_w: float | None = None
    head_xy: tuple[float, float] | None = None
    objects: list[ObjectHit] | None = None  # None = chưa quét ROI lần nào
    mouth: float | None = None
    gaze_x: float | None = None
    intruders: list[tuple[Person, bool]] = field(default_factory=list)  # (người, đứng?)
    neighbors: list[str] = field(default_factory=list)


def head_point(p: Person) -> tuple[float, float] | None:
    for idx in (NOSE, L_EYE, R_EYE):
        q = p.kp(idx)
        if q:
            return q
    return (p.box.cx, p.box.y1 + 0.12 * p.box.h) if p.box.h > 0 else None


def wrists(p: Person) -> list[tuple[float, float]]:
    return [q for q in (p.kp(L_WRIST, 0.25), p.kp(R_WRIST, 0.25)) if q]


def arm_extended_toward(p: Person, sw: float, direction: float) -> bool:
    """Cổ tay vươn ra khỏi thân (> 0,8 × bề rộng vai tính từ giữa vai) về phía `direction` (±1 theo x ảnh)."""
    ls, rs = p.kp(L_SHOULDER), p.kp(R_SHOULDER)
    if not ls or not rs:
        return False
    mid = (ls[0] + rs[0]) / 2
    return any((x - mid) * direction > ARM_EXTENSION * sw for x, _ in wrists(p))


def object_hits(dets: list[tuple[str, float, Box]], person: Person | None) -> list[ObjectHit]:
    out = []
    ws = wrists(person) if person else []
    sw = None
    if person is not None:
        sw = max(person.box.w * 0.4, 8.0)
    for label, score, box in dets:
        if label not in INTEREST_LABELS:
            continue
        near = False
        if ws and sw:
            grown = Box(box.x1 - 0.6 * sw, box.y1 - 0.6 * sw, box.x2 + 0.6 * sw, box.y2 + 0.6 * sw)
            near = any(grown.contains(x, y) for x, y in ws)
        held_up = bool(near and len(ws) == 2 and box.cy < sum(y for _, y in ws) / 2)
        out.append(ObjectHit(label, score, box, near, held_up))
    return out


def seat_cues(
    view: SeatView, others: dict[str, SeatView], policy: PolicyProfile
) -> dict[Behavior, Cue | None]:
    cues: dict[Behavior, Cue | None] = {}
    p = view.person
    if p is None:
        return cues
    allowed = set(policy.allowed_objects)

    # V03 — người thừa trong vùng ghế (người đứng gần ⇒ nhiều khả năng là giám thị, điểm thấp)
    if view.intruders:
        seated = [q for q, standing in view.intruders if not standing]
        cues[Behavior.V03_EXTRA_PERSON] = Cue(
            1.0 if seated else 0.3, {"extra_persons": len(view.intruders), "seated": len(seated)}
        )
    else:
        cues[Behavior.V03_EXTRA_PERSON] = Cue(0.0)

    # V04/V05/V06/V07/V12 — vật thể cấm trong vùng bàn/tay
    if view.objects is not None:
        best: dict[Behavior, Cue] = {}
        for hit in view.objects:
            b = OBJECT_BEHAVIOR.get(hit.label)
            if b is None or hit.label in allowed:
                continue
            factor = 1.0 if hit.near_hands else (0.75 if b is Behavior.V04_PHONE_USE else 0.85)
            s = det_strength(hit.score) * factor
            if b not in best or s > best[b].score:
                best[b] = Cue(
                    s,
                    {
                        "object": hit.label,
                        "det_score": round(hit.score, 3),
                        "in_hand": hit.near_hands,
                    },
                )
            if b is Behavior.V04_PHONE_USE and hit.held_up:
                s12 = det_strength(hit.score)
                if (
                    Behavior.V12_PHOTO_OF_EXAM not in best
                    or s12 > best[Behavior.V12_PHOTO_OF_EXAM].score
                ):
                    best[Behavior.V12_PHOTO_OF_EXAM] = Cue(
                        s12, {"object": hit.label, "held_up": True, "experimental": True}
                    )
        for b in (
            Behavior.V04_PHONE_USE,
            Behavior.V05_WEARABLE,
            Behavior.V07_NOTES,
            Behavior.V12_PHOTO_OF_EXAM,
        ):
            cues[b] = best.get(b, Cue(0.0))
        if Behavior.V06_EARPIECE in best:
            cues[Behavior.V06_EARPIECE] = best[Behavior.V06_EARPIECE]
    # Tín hiệu yếu cho V04: cúi đầu lâu + hai tay khuất (điện thoại dưới gầm bàn) — một mình không đủ bật
    ws = wrists(p)
    if view.delta is not None and view.delta[1] < -20.0 and not ws:
        prev = cues.get(Behavior.V04_PHONE_USE)
        if prev is None or prev.score < 0.35:
            cues[Behavior.V04_PHONE_USE] = Cue(
                0.35, {"hands_hidden": True, "head_down_deg": round(view.delta[1], 1)}
            )

    # V06 — tay áp tai kéo dài (tai nghe siêu nhỏ); tín hiệu mềm, cần RF (V18) để chắc chắn
    if view.shoulder_w:
        ears = [q for q in (p.kp(L_EAR), p.kp(R_EAR)) if q]
        if ears and ws:
            d = min(math.dist(w, e) for w in ws for e in ears) / view.shoulder_w
            s = 0.75 if d < 0.45 else 0.0
            prev = cues.get(Behavior.V06_EARPIECE)
            if prev is None or s > prev.score:
                cues[Behavior.V06_EARPIECE] = Cue(s, {"hand_to_ear": round(d, 2)})
        elif Behavior.V06_EARPIECE not in cues:
            cues[Behavior.V06_EARPIECE] = Cue(0.0)

    # V08/V09/V10 — quan hệ với láng giềng (chỉ láng giềng đang có người ngồi, cùng camera)
    look_best, look_feat = 0.0, {}
    talk_best, talk_feat = 0.0, {}
    pass_best, pass_feat = 0.0, {}
    me = view.head_xy
    unit = view.shoulder_w
    for nk in view.neighbors:
        n = others.get(nk)
        if n is None or n.person is None or me is None or not unit or n.head_xy is None:
            continue
        dxn = (n.head_xy[0] - me[0]) / unit
        if abs(dxn) < 0.8:
            continue  # láng giềng trước/sau (gần như cùng cột trên ảnh): hướng quay không phân biệt được
        if math.dist(me, n.head_xy) / ((unit + (n.shoulder_w or unit)) / 2) < MIN_NEIGHBOR_SEP:
            continue
        direction = 1.0 if dxn > 0 else -1.0
        if view.delta is not None and view.pose is not None and view.pose.frontal:
            match = view.delta[0] * direction
            if view.gaze_x is not None:
                match += GAZE_GAIN_DEG * view.gaze_x * direction
            s = _sig((match - LOOK_YAW_DEG) / LOOK_SLOPE_DEG) * min(1.0, view.pose.conf / 0.5)
            if view.delta[1] > 12.0:
                s *= 0.3  # đang ngẩng nhìn lên (đồng hồ/bảng), không phải nhìn xuống bàn bên cạnh
            if s > look_best:
                look_best, look_feat = (
                    s,
                    {
                        "toward": n.label,
                        "yaw_dev_deg": round(match, 1),
                        "pitch_dev_deg": round(view.delta[1], 1),
                    },
                )
            if n.delta is not None and n.pose is not None and n.pose.frontal:
                their = -n.delta[0] * direction
                if match > 20.0 and their > 20.0:
                    s9 = 0.7 + 0.3 * (view.mouth or 0.0)
                    if s9 > talk_best:
                        talk_best, talk_feat = (
                            s9,
                            {
                                "with": n.label,
                                "mutual_facing": True,
                                "mouth": round(view.mouth or 0.0, 2),
                            },
                        )
        nw = wrists(n.person)
        mine = wrists(p)
        if mine and nw and n.shoulder_w:
            mean_sw = (unit + n.shoulder_w) / 2
            d = min(math.dist(a, b) for a in mine for b in nw) / mean_sw
            lo, hi = sorted((me[0], n.head_xy[0]))
            between = any(lo < x < hi for x, _ in mine + nw)
            reach = arm_extended_toward(p, unit, direction) or arm_extended_toward(
                n.person, n.shoulder_w, -direction
            )
            if d < 0.5 and between and reach:
                s10 = 0.9
                if s10 > pass_best:
                    pass_best, pass_feat = s10, {"with": n.label, "hand_gap": round(d, 2)}
    if view.delta is not None and view.pose is not None:
        cues[Behavior.V08_LOOKING_AT_NEIGHBOR] = Cue(look_best, look_feat)
    if view.mouth is not None and view.mouth >= 0.6 and talk_best < 0.5 * view.mouth:
        talk_best, talk_feat = (
            0.5 * view.mouth,
            {"mouth": round(view.mouth, 2), "mutual_facing": False},
        )
    cues[Behavior.V09_TALKING] = Cue(talk_best, talk_feat)
    cues[Behavior.V10_PASSING_OBJECT] = Cue(pass_best, pass_feat)
    return cues
