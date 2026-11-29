"""Log có cấu trúc (structlog): JSON ở prod, dạng đọc được ở dev. Mỗi request có request_id."""

from __future__ import annotations

import logging
import sys

import structlog


def configure_logging(env: str) -> None:
    shared: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
    ]
    renderer: structlog.types.Processor
    if env == "prod":
        renderer = structlog.processors.JSONRenderer()
        shared.append(structlog.processors.format_exc_info)
    else:
        # Traceback THUẦN: mặc định structlog dùng rich với show_locals=True — in mọi biến cục bộ (có thể lộ mật
        # khẩu/token/khóa API vào log) và tô màu đồng bộ trên event loop: vài lỗi dưới tải chặn worker hàng chục
        # giây, 100% CPU kể cả khi hết tải (đo ở load test P6.3)
        renderer = structlog.dev.ConsoleRenderer(
            colors=sys.stderr.isatty(), exception_formatter=structlog.dev.plain_traceback
        )
    structlog.configure(
        processors=[*shared, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )
    logging.basicConfig(
        level=logging.WARNING, stream=sys.stderr, format="%(levelname)s %(name)s: %(message)s"
    )
