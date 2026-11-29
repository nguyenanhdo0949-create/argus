"""Ngân sách kết nối PostgreSQL theo số worker (P6.3): tái hiện đúng tình huống load test."""

from __future__ import annotations

from argus_api.db.session import max_connections_per_process, pool_budget


def test_per_process_connections() -> None:
    assert max_connections_per_process(10) == 23  # pool 10 + tràn 5 + owner 3 + 5
    assert max_connections_per_process(5) == 15


def test_default_fits_four_workers() -> None:
    # Mặc định (pool 10) với 4 worker ⇒ 92 ≤ 95 khả dụng (max_connections 100 − 5 dự phòng)
    assert pool_budget(4, 10, 100) == (True, 92, 10)
    # 8 worker cần giảm pool: khuyến nghị lớn nhất vừa ngân sách
    ok, need, best = pool_budget(8, 10, 100)
    assert (
        not ok
        and need == 184
        and 8 * max_connections_per_process(best) <= 95 < 8 * max_connections_per_process(best + 1)
    )


def test_recommendation_never_below_one() -> None:
    ok, _, best = pool_budget(16, 10, 100)
    assert not ok and best == 1
