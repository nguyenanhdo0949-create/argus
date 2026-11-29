import time

from argus_contracts.ids import uuid7, uuid7_timestamp_ms


def test_uuid7_version_and_variant() -> None:
    u = uuid7()
    assert u.version == 7
    assert (u.int >> 62) & 0b11 == 0b10


def test_uuid7_is_time_ordered_and_unique() -> None:
    ids = [uuid7() for _ in range(5000)]
    assert len(set(ids)) == len(ids)
    assert ids == sorted(ids, key=lambda x: x.int)


def test_uuid7_timestamp_close_to_now() -> None:
    now_ms = time.time_ns() // 1_000_000
    assert abs(uuid7_timestamp_ms(uuid7()) - now_ms) < 2_000
