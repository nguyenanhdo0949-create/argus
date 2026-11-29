"""Cấu hình Edge Agent (biến môi trường tiền tố ARGUS_EDGE_ hoặc file .env.edge)."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class EdgeSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ARGUS_EDGE_", env_file=".env.edge", extra="ignore"
    )

    core_url: str = "http://127.0.0.1:8000"
    name: str = "edge-01"
    data_dir: Path = Path("var/edge")
    models_dir: Path = Path("models")
    provider: str = Field("auto", description="auto | cuda | dml | cpu")
    model_precision: str = Field(
        "auto", description="auto | fp32 | fp16 | int8 — auto: GPU⇒FP16, CPU⇒FP32"
    )
    verify_tls: bool = True
    #: CA của máy chủ (cổng mTLS dùng chứng chỉ do CA nội bộ/doanh nghiệp cấp) — để trống = kho CA hệ thống
    server_ca_file: Path | None = None
    cert_renew_before_days: float = 30.0
    timeout_s: float = 10.0

    #: Ghi đè nguồn camera theo camera_id (vd camera USB tại chỗ, file video khi kiểm thử/demo)
    source_overrides: dict[str, str] = Field(default_factory=dict)

    target_fps: float = 8.0
    #: Bộ phân bổ khung hình (P6.3): ngân sách giây-bận/giây của bộ suy luận dùng chung, sàn phủ sóng mỗi camera,
    #: trọng số cho phòng đang có sự kiện nghi vấn mở
    infer_budget: float = 0.9
    #: Dưới ngưỡng dung lượng trống này (MB) thì ngừng ghi clip bằng chứng — tránh đầy đĩa làm hỏng hàng đợi sự kiện
    evidence_min_free_mb: int = 2048
    min_fps: float = 0.5
    suspect_weight: float = 2.0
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

    #: Ghi liên tục theo đoạn ~2 s KHÔNG mã hóa lại (P2.7) — mặc định TẮT; trường bật khi chính sách lưu giữ cho phép.
    #: Chỉ nguồn có luồng nén sẵn (rtsp://, file:); camera USB không có luồng H.264 để sao chép.
    continuous_recording: bool = False
    segment_seconds: float = 2.0
    #: Khớp chính sách "Video ghi liên tục (tại Edge)" mặc định 30 ngày; hạn mức đĩa chặn trước nếu đầy
    segment_retain_hours: float = 720.0
    segment_quota_gb: float = 50.0
    #: Khi có đoạn phủ khoảng cần: clip bằng chứng = ghép đoạn gốc (đúng chất lượng camera, không mã hóa lại)
    evidence_from_segments: bool = True
    #: Kèm clip cùng khoảnh khắc từ MỌI camera khác của phòng (cắt từ đoạn ghi liên tục) — phát đồng bộ ở Console
    evidence_all_angles: bool = True

    #: Âm thanh (Lớp L3) — mặc định TẮT; bật khi phòng có mảng mic và người phụ trách đã đồng ý
    audio_enabled: bool = False
    audio_device: str | None = None
    audio_channels: int = 4
    audio_array: str = Field(
        "circular:4:0.1", description="circular:<n>:<bán kính m> | linear:<n>:<khoảng cách m>"
    )
    audio_pose: str = Field(
        "4,0.3,90", description="x,y,hướng (m, m, độ) của mảng trong sơ đồ phòng"
    )
    audio_sector: str | None = Field(
        "-90,90", description="Dải góc hợp lệ (mảng gắn tường: nửa phía trước)"
    )
    audio_block_s: float = 8.0

    #: Vô tuyến (Lớp L4) — cảm biến ESP32 (apps/rf-sensor); mặc định TẮT
    rf_enabled: bool = False
    rf_ports: list[str] = Field(
        default_factory=list, description="Cổng nối tiếp của cảm biến, vd COM5"
    )
    rf_udp_port: int | None = None
    rf_udp_host: str = Field(
        "127.0.0.1",
        description="Giao diện nghe UDP — IP card mạng LAN phòng thi, không dùng 0.0.0.0",
    )
    rf_sensors: dict[str, str] = Field(
        default_factory=dict, description="sensor_id → 'x,y' (m) trong sơ đồ phòng"
    )
    rf_p0_dbm: float = -59.0
    rf_path_loss_n: float = 2.2
    rf_ignore_zones: list[str] = Field(
        default_factory=list, description="'x0,y0,x1,y1' — bàn nộp điện thoại, bàn giám thị"
    )

    @field_validator("server_ca_file", mode="before")
    @classmethod
    def _empty_ca_is_none(cls, v: object) -> object:
        """ARGUS_EDGE_SERVER_CA_FILE= (rỗng) ⇒ dùng kho CA hệ thống — không hiểu nhầm thành thư mục hiện hành."""
        return None if v in ("", None) else v

    @property
    def key_file(self) -> Path:
        return self.data_dir / "edge.key"

    def tls_verify(self) -> bool | str:
        """Giá trị `verify` cho httpx: CA riêng của máy chủ nếu cấu hình, ngược lại True/False."""
        if self.server_ca_file is not None:
            return str(self.server_ca_file)
        return self.verify_tls

    def load_key(self) -> str | None:
        env = os.environ.get("ARGUS_EDGE_API_KEY")
        if env:
            return env.strip()
        return self.key_file.read_text("utf-8").strip() if self.key_file.exists() else None

    def save_key(self, key: str) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.key_file.write_text(key, "utf-8")
        with contextlib.suppress(
            OSError
        ):  # chỉ chủ sở hữu đọc được (POSIX); Windows dựa vào ACL thư mục
            self.key_file.chmod(0o600)
