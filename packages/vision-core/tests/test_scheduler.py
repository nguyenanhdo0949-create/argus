"""Bộ phân bổ "đổ nước": tôn trọng ngân sách, công bằng max-min có trọng số, sàn phủ sóng, không lãng phí."""

from __future__ import annotations

import math
import random

from argus_vision.scheduler import Demand, RateAllocator, water_fill


def _load(demands: list[Demand], rates: dict[str, float]) -> float:
    return sum(d.cost_s * rates[d.key] for d in demands)


def test_enough_capacity_everyone_gets_wanted_rate() -> None:
    ds = [Demand("a", 0.015, 8), Demand("b", 0.020, 8)]  # 0,28 s/s < 0,9
    rates, over = water_fill(ds, 0.9)
    assert rates == {"a": 8, "b": 8} and not over


def test_overload_is_max_min_fair_and_fills_budget() -> None:
    # 6 camera × 8 khung/s × 25 ms = 1,2 s/s > 0,9 ⇒ cùng hạ xuống 6 khung/s
    ds = [Demand(f"c{i}", 0.025, 8) for i in range(6)]
    rates, over = water_fill(ds, 0.9)
    assert over and all(math.isclose(r, 6.0, rel_tol=1e-6) for r in rates.values())
    assert math.isclose(_load(ds, rates), 0.9, rel_tol=1e-6)


def test_cheap_camera_capped_surplus_goes_to_others() -> None:
    # camera "nhẹ" chỉ cần 2 khung/s ⇒ phần dư chuyển cho camera nặng
    ds = [Demand("light", 0.02, 2), Demand("heavy1", 0.05, 8), Demand("heavy2", 0.05, 8)]
    rates, over = water_fill(ds, 0.6)
    assert over and rates["light"] == 2
    assert math.isclose(rates["heavy1"], rates["heavy2"]) and math.isclose(
        _load(ds, rates), 0.6, rel_tol=1e-6
    )


def test_weight_prioritises_suspicious_room() -> None:
    ds = [Demand("normal", 0.05, 8, weight=1.0), Demand("suspect", 0.05, 8, weight=2.0)]
    rates, _ = water_fill(ds, 0.6)  # 12 khung/s chia theo 1:2
    assert math.isclose(rates["suspect"], 2 * rates["normal"], rel_tol=1e-6) and math.isclose(
        rates["suspect"], 8.0, rel_tol=1e-6
    )


def test_exhausted_budget_scales_floors_and_flags() -> None:
    ds = [Demand(f"c{i}", 0.5, 8, lo=1.0) for i in range(4)]  # sàn cần 2 s/s > 0,9
    rates, over = water_fill(ds, 0.9)
    assert (
        over
        and math.isclose(_load(ds, rates), 0.9, rel_tol=1e-6)
        and len({round(r, 9) for r in rates.values()}) == 1
    )


def test_properties_randomised() -> None:
    rng = random.Random(20261123)  # cố định ⇒ tái lập
    for _ in range(500):
        n = rng.randint(1, 16)
        ds = [
            Demand(
                f"c{i}",
                rng.uniform(0.001, 0.3),
                (hi := rng.uniform(0.5, 15)),
                lo=min(0.5, hi),
                weight=rng.uniform(0.1, 3),
            )
            for i in range(n)
        ]
        budget = rng.uniform(0.05, 4)
        rates, over = water_fill(ds, budget)
        load = _load(ds, rates)
        assert load <= budget * (1 + 1e-6)  # không bao giờ vượt ngân sách
        assert all(rates[d.key] <= d.hi + 1e-9 for d in ds)  # không vượt mong muốn
        if not over:
            assert all(math.isclose(rates[d.key], d.hi) for d in ds)
        elif sum(d.cost_s * d.lo for d in ds) < budget:
            assert load >= budget * (1 - 1e-4)  # không lãng phí ngân sách
            assert all(rates[d.key] >= d.lo - 1e-9 for d in ds)  # giữ sàn phủ sóng
            # max-min: camera chưa đạt mong muốn có w·λ như nhau ⇒ tỷ lệ tốc độ/trọng số bằng nhau
            free = [rates[d.key] / d.weight for d in ds if d.lo + 1e-9 < rates[d.key] < d.hi - 1e-9]
            assert not free or max(free) - min(free) <= 1e-6 * max(1.0, max(free))


def test_allocator_tracks_measured_cost() -> None:
    a = RateAllocator(budget=0.9, refresh_s=0.0)
    for k in ("a", "b", "c"):
        a.register(k, hi=8)
    # chưa đo: chi phí mặc định 50 ms ⇒ 3×8×0,05 = 1,2 s/s > 0,9 ⇒ quá tải, mỗi camera 0,9/(3×0,05) = 6 khung/s
    assert math.isclose(a.rate("a"), 6.0, rel_tol=1e-6) and a.overloaded
    for _ in range(50):
        for k in ("a", "b", "c"):
            a.observe(k, 0.01)  # thực đo 10 ms/khung ⇒ dư sức
    assert a.rate("a") == 8 and not a.overloaded
    for _ in range(50):
        a.observe("c", 0.2)  # camera c đắt bất thường (phòng đông, nhiều ROI)
    r = {k: a.rate(k) for k in "abc"}
    # Công bằng theo TỐC ĐỘ (mọi phòng cùng độ phân giải thời gian) chứ không theo thời gian GPU — phòng đông người
    # không bị giám sát thưa hơn: cả ba cùng 0,9 / (0,01 + 0,01 + 0,2) ≈ 4,09 khung/s
    assert a.overloaded and all(math.isclose(v, 0.9 / 0.22, rel_tol=1e-3) for v in r.values())
    snap = a.snapshot()
    assert snap["infer_utilization"] <= 0.9 + 1e-6 and set(snap["cameras"]) == {"a", "b", "c"}
    a.unregister("c")
    assert a.rate("a") == 8 and not a.overloaded


def test_feedback_cap_lowers_everyone_equally() -> None:
    rates, over = water_fill(
        [Demand("a", 0.01, 8), Demand("b", 0.01, 8, weight=2.0)], 0.9, lam_cap=3.0
    )
    assert over and rates == {"a": 3.0, "b": 6.0}  # trần áp lên mực nước chung, giữ tỷ lệ trọng số


class _Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_aimd_feedback_finds_hidden_bottleneck_and_recovers() -> None:
    clk = _Clock()
    a = RateAllocator(budget=0.9, refresh_s=0.0, window_s=1.0, clock=clk)
    for k in ("a", "b", "offline"):
        a.register(k, hi=8)
    for k in ("a", "b"):
        a.observe(k, 0.005)  # GPU rẻ: 5 ms/khung (camera "offline" giữ chi phí mặc định 50 ms)
    assert a.rate("a") == 8  # theo ngân sách GPU: 2×8×0,005 + 8×0,05 = 0,48 ≤ 0,9 ⇒ dư sức
    # Cửa sổ 1: camera chỉ đạt 4 khung/s (nút thắt ẩn: GIL/giải mã) ⇒ hạ trần 0,85 × 8 = 6,8
    for _ in range(3):
        a.observe("a", 0.005)
        a.observe("b", 0.005)
    clk.t += 1.0
    assert math.isclose(a.rate("a"), 6.8, rel_tol=1e-6) and a.overloaded
    # Camera "offline" không có khung nào ⇒ không bị coi là chậm, không kéo hệ thống xuống thêm
    # Cửa sổ 2..: đạt đủ tốc độ được cấp ⇒ trần tăng 0,5 khung/s mỗi cửa sổ tới khi gỡ hẳn
    for _ in range(4):
        for _ in range(8):
            a.observe("a", 0.005)
            a.observe("b", 0.005)
        clk.t += 1.0
        a.rate("a")
    assert a.rate("a") == 8 and not a.overloaded and a.snapshot()["feedback_cap_fps"] is None
