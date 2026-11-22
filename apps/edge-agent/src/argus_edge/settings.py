"""Cấu hình Edge Agent (biến môi trường tiền tố ARGUS_EDGE_ hoặc file .env.edge)."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class EdgeSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARGUS_EDGE_", env_file=".env.edge", extra="ignore")

    core_url: str = "http://127.0.0.1:8000"
    name: str = "edge-01"
    data_dir: Path = Path("var/edge")
    models_dir: Path = Path("models")
    provider: str = Field("auto", description="auto | cuda | dml | cpu")
    verify_tls: bool = True
    timeout_s: float = 10.0

    #: Ghi đè nguồn camera theo camera_id (vd camera USB tại chỗ, file video khi kiểm thử/demo)
    source_overrides: dict[str, str] = Field(default_factory=dict)

    target_fps: float = 8.0
    roi_budget: int = 6
    facemesh: bool = True
    identity: bool = True

    batch_max: int = 200
    upload_interval_s: float = 1.0
    heartbeat_s: float = 15.0
    config_refresh_s: float = 60.0
    state_refresh_s: float = 10.0
    keep_sent_days: int = 7

    clip_pre_s: float = 8.0
    clip_post_s: float = 6.0
    clip_fps: float = 8.0
    clip_width: int = 960
    evidence: bool = True

    @property
    def key_file(self) -> Path:
        return self.data_dir / "edge.key"

    def load_key(self) -> str | None:
        env = os.environ.get("ARGUS_EDGE_API_KEY")
        if env:
            return env.strip()
        return self.key_file.read_text("utf-8").strip() if self.key_file.exists() else None

    def save_key(self, key: str) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.key_file.write_text(key, "utf-8")
        with contextlib.suppress(OSError):  # chỉ chủ sở hữu đọc được (POSIX); Windows dựa vào ACL thư mục
            self.key_file.chmod(0o600)
