"""Cấu hình Edge: biến rỗng không bị hiểu nhầm thành đường dẫn (bộ cài đặt để trống khi Core dùng CA công khai)."""

from __future__ import annotations

from pathlib import Path

import pytest
from argus_edge.settings import EdgeSettings


def test_empty_server_ca_means_system_trust_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARGUS_EDGE_SERVER_CA_FILE", "")
    s = EdgeSettings(_env_file=None)  # type: ignore[call-arg]
    assert s.server_ca_file is None
    assert s.tls_verify() is True


def test_server_ca_path_is_used_for_tls(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    ca = tmp_path / "server-ca.crt"
    monkeypatch.setenv("ARGUS_EDGE_SERVER_CA_FILE", str(ca))
    s = EdgeSettings(_env_file=None)  # type: ignore[call-arg]
    assert s.tls_verify() == str(ca)
