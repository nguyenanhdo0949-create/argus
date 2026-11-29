"""Log lỗi không in biến cục bộ (P6.3): rich `show_locals` từng làm lộ bí mật vào log và chặn event loop dưới tải."""

from __future__ import annotations

import pytest
import structlog
from argus_api.logging import configure_logging


@pytest.mark.parametrize("env", ["dev", "prod"])
def test_exception_log_has_traceback_but_no_locals(
    env: str, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(env)
    try:

        def ingest() -> None:
            api_key = "edge_KHONG-DUOC-LOT-VAO-LOG"  # noqa: F841 — biến cục bộ chứa bí mật
            raise RuntimeError("simulated-failure")

        try:
            ingest()
        except RuntimeError:
            structlog.get_logger().exception("unhandled_error", path="/api/v1/edge/events")
        err = capsys.readouterr().err
        assert "simulated-failure" in err and "ingest" in err  # vẫn có traceback để gỡ lỗi
        assert "edge_KHONG-DUOC-LOT-VAO-LOG" not in err
    finally:
        structlog.reset_defaults()
        with capsys.disabled():
            configure_logging("dev")
