"""Máy khách HTTP tới Core (khóa API riêng từng Edge trong header X-Edge-Key).

Phân loại lỗi để hàng đợi xử lý đúng:
- `CoreUnavailable`: mất mạng, hết thời gian, 5xx, 429 ⇒ thử lại sau (dữ liệu vẫn nằm trong SQLite);
- `CoreRejected`: 4xx khác ⇒ dữ liệu sai/không được phép ⇒ thư chết, không thử lại vô hạn.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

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


class CoreClient:
    def __init__(self, base_url: str, api_key: str | None, *, timeout_s: float = 10.0, verify: bool = True, transport: httpx.BaseTransport | None = None) -> None:
        headers = {"User-Agent": f"argus-edge/{__version__}"}
        if api_key:
            headers["X-Edge-Key"] = api_key
        self._http = httpx.Client(base_url=base_url.rstrip("/"), headers=headers, timeout=timeout_s, verify=verify, transport=transport)
        # Tải bằng chứng thẳng lên kho S3 qua URL ký sẵn (không đi qua Core, không kèm khóa Edge)
        self._upload = httpx.Client(timeout=120.0, verify=verify, transport=transport)

    def close(self) -> None:
        self._http.close()
        self._upload.close()

    def _call(self, method: str, path: str, **kw: Any) -> Any:
        try:
            r = self._http.request(method, path, **kw)
        except httpx.HTTPError as exc:
            raise CoreUnavailable(str(exc)) from exc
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
    def activate(self, code: str) -> dict[str, Any]:
        out: dict[str, Any] = self._call("POST", "/api/v1/edge/activate", json={"activation_code": code.strip().upper(), "version": __version__})
        return out

    def whoami(self) -> dict[str, Any]:
        out: dict[str, Any] = self._call("GET", "/api/v1/edge/whoami")
        return out

    def config(self) -> list[EdgeSessionConfig]:
        return [EdgeSessionConfig.model_validate(x) for x in self._call("GET", "/api/v1/edge/config")]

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

    def verify_face(self, session_id: str, seat_assignment_id: str, embedding: list[float], quality: float) -> dict[str, Any]:
        out: dict[str, Any] = self._call(
            "POST",
            "/api/v1/edge/verify-face",
            json={"session_id": session_id, "seat_assignment_id": seat_assignment_id, "embedding": embedding, "quality": quality},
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
