"""Máy khách HTTP tới Core (khóa API riêng từng Edge trong header X-Edge-Key + chứng chỉ client mTLS).

Phân loại lỗi để hàng đợi xử lý đúng:
- `CoreUnavailable`: mất mạng, hết thời gian, 5xx, 429 ⇒ thử lại sau (dữ liệu vẫn nằm trong SQLite);
- `CoreRejected`: 4xx khác ⇒ dữ liệu sai/không được phép ⇒ thư chết, không thử lại vô hạn.
"""

from __future__ import annotations

import os
import ssl
import time
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import certifi
import httpx
from argus_contracts import EdgeHeartbeat, EdgeSessionConfig

from argus_edge import __version__


class CoreUnavailable(Exception):
    pass


class CoreRejected(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


def tls_context(verify: bool | str, cert: tuple[str, str] | None = None) -> ssl.SSLContext:
    """Ngữ cảnh TLS tự dựng — KHÔNG dùng `httpx.Client(verify=<str>, cert=...)`.

    httpx 0.28 bỏ qua `cert` khi `verify` là đường dẫn CA (nhánh chuỗi trả về sớm) ⇒ Edge kết nối mà không
    trình chứng chỉ client. Dựng `SSLContext` rồi `load_cert_chain` tránh được lỗi này và lời cảnh báo deprecate.
    """
    if verify is False:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    elif isinstance(verify, str):
        ctx = (
            ssl.create_default_context(capath=verify)
            if os.path.isdir(verify)
            else ssl.create_default_context(cafile=verify)
        )
    else:
        ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    if cert is not None:
        ctx.load_cert_chain(*cert)
    return ctx


class CoreClient:
    def __init__(
        self,
        base_url: str,
        api_key: str | None,
        *,
        timeout_s: float = 10.0,
        verify: bool | str = True,
        transport: httpx.BaseTransport | None = None,
        cert: tuple[str, str] | None = None,
    ) -> None:
        """verify: True/False hoặc đường dẫn CA của máy chủ; cert: (chứng chỉ, khóa) client mTLS."""
        headers = {"User-Agent": f"argus-edge/{__version__}"}
        if api_key:
            headers["X-Edge-Key"] = api_key
        self._verify = verify
        self.responses = (
            0  # số phản hồi thật từ Core (mã < 500) — Uplink dùng để nhận biết kết nối vừa trở lại
        )
        self._opts: dict[str, Any] = {
            "base_url": base_url.rstrip("/"),
            "headers": headers,
            "timeout": timeout_s,
            "transport": transport,
        }
        self._http = httpx.Client(**self._opts, verify=tls_context(verify, cert))
        # Tải bằng chứng thẳng lên kho S3 qua URL ký sẵn (không đi qua Core, không kèm khóa/chứng chỉ Edge)
        self._upload = httpx.Client(timeout=120.0, verify=tls_context(verify), transport=transport)

    def close(self) -> None:
        self._http.close()
        self._upload.close()

    def use_cert(self, cert: tuple[str, str] | None) -> None:
        """Nạp lại chứng chỉ client sau khi gia hạn (ngữ cảnh TLS cũ giữ chứng chỉ cũ)."""
        old, self._http = (
            self._http,
            httpx.Client(**self._opts, verify=tls_context(self._verify, cert)),
        )
        old.close()

    def _call(self, method: str, path: str, **kw: Any) -> Any:
        try:
            r = self._http.request(method, path, **kw)
        except httpx.HTTPError as exc:
            raise CoreUnavailable(str(exc)) from exc
        if r.status_code < 500 and r.status_code != 429:
            self.responses += 1
        if r.status_code >= 500 or r.status_code == 429:
            raise CoreUnavailable(f"{r.status_code}: {r.text[:200]}")
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail") or r.text
            except ValueError:
                detail = r.text
            raise CoreRejected(r.status_code, str(detail)[:500])
        if r.status_code == 204 or not r.content:
            return None
        return r.json()

    # ── vòng đời ──────────────────────────────────────────────────
    def activate(self, code: str, csr_pem: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"activation_code": code.strip().upper(), "version": __version__}
        if csr_pem:
            body["csr_pem"] = csr_pem
        out: dict[str, Any] = self._call("POST", "/api/v1/edge/activate", json=body)
        return out

    def renew_cert(self, csr_pem: str) -> dict[str, Any]:
        out: dict[str, Any] = self._call("POST", "/api/v1/edge/cert", json={"csr_pem": csr_pem})
        return out

    def whoami(self) -> dict[str, Any]:
        out: dict[str, Any] = self._call("GET", "/api/v1/edge/whoami")
        return out

    def clock_offset(self) -> float:
        """Giờ Core trừ giờ máy Edge (giây; dương = Edge chậm hơn), ước lượng từ tiêu đề `Date` của phản hồi.

        `Date` cắt về giây (RFC 9110) ⇒ cộng 0,5 s và lấy giờ Edge ở giữa lượt gửi-nhận: sai số ±0,5 s, đủ phát hiện
        máy chưa đồng bộ NTP (sự kiện, clip, phát lại nhiều góc quay đều dựa trên giờ thực của Edge)."""
        try:
            t0 = time.time()
            r = self._http.get("/api/v1/version")
            t1 = time.time()
        except httpx.HTTPError as exc:
            raise CoreUnavailable(str(exc)) from exc
        date = r.headers.get("date")
        if not date:
            raise CoreRejected(r.status_code, "Core không gửi tiêu đề Date")
        return parsedate_to_datetime(date).timestamp() + 0.5 - (t0 + t1) / 2

    def config(self) -> list[EdgeSessionConfig]:
        return [
            EdgeSessionConfig.model_validate(x) for x in self._call("GET", "/api/v1/edge/config")
        ]

    def session_state(self, session_id: str) -> dict[str, Any]:
        out: dict[str, Any] = self._call("GET", f"/api/v1/edge/sessions/{session_id}/state")
        return out

    # ── dữ liệu ───────────────────────────────────────────────────
    def post_events(self, batch: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = self._call("POST", "/api/v1/edge/events", json=batch)
        return out

    def post_signals(self, rows: list[dict[str, Any]]) -> None:
        self._call("POST", "/api/v1/edge/signals", json=rows)

    def heartbeat(self, hb: EdgeHeartbeat) -> None:
        self._call("POST", "/api/v1/edge/heartbeat", json=hb.model_dump(mode="json"))

    def verify_face(
        self, session_id: str, seat_assignment_id: str, embedding: list[float], quality: float
    ) -> dict[str, Any]:
        out: dict[str, Any] = self._call(
            "POST",
            "/api/v1/edge/verify-face",
            json={
                "session_id": session_id,
                "seat_assignment_id": seat_assignment_id,
                "embedding": embedding,
                "quality": quality,
            },
        )
        return out

    # ── bằng chứng ────────────────────────────────────────────────
    def presign(self, body: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = self._call("POST", "/api/v1/edge/evidence/presign", json=body)
        return out

    def upload(self, url: str, headers: dict[str, str], path: Path) -> None:
        data = path.read_bytes()
        try:
            r = self._upload.put(url, content=data, headers=headers)
        except httpx.HTTPError as exc:
            raise CoreUnavailable(str(exc)) from exc
        if r.status_code >= 300:
            if r.status_code >= 500:
                raise CoreUnavailable(f"S3 {r.status_code}")
            raise CoreRejected(r.status_code, r.text[:300])

    def complete(self, evidence_id: str) -> dict[str, Any]:
        out: dict[str, Any] = self._call("POST", f"/api/v1/edge/evidence/{evidence_id}/complete")
        return out
