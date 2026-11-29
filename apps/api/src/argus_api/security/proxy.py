"""Tin header chuyển tiếp (X-Forwarded-*) CHỈ khi kết nối đến từ reverse proxy khai báo.

Thay cho `uvicorn --proxy-headers`: uvicorn tin X-Forwarded-For từ FORWARDED_ALLOW_IPS (mặc định 127.0.0.1) rồi
GHI ĐÈ `scope["client"]` ⇒ ứng dụng mất IP của kết nối TCP trực tiếp. Mà quyết định "header dấu vân tay mTLS có
đáng tin không" phải dựa trên kết nối trực tiếp (là proxy hay không), không phải IP Edge gốc trong XFF — nếu
không: Edge ở mạng 10.x luôn bị coi là không có chứng chỉ, hoặc quản trị viên thêm cả mạng Edge vào danh sách tin
cậy ⇒ máy trong mạng đó gọi thẳng Core với header giả.

Middleware này (một danh sách `ARGUS_TRUSTED_PROXIES` cho mọi việc):
- lưu IP kết nối trực tiếp vào `scope["argus.peer"]`;
- chỉ khi IP đó thuộc proxy tin cậy: `client` = địa chỉ KHÔNG tin cậy ngoài cùng bên phải của X-Forwarded-For
  (máy khách tự chèn XFF giả ở bên trái — vô hại), `scheme` theo X-Forwarded-Proto.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable
from functools import lru_cache

from starlette.types import ASGIApp, Receive, Scope, Send

PEER_KEY = "argus.peer"


class TrustedNetworks:
    def __init__(self, cidrs: Iterable[str]) -> None:
        self._nets = tuple(ipaddress.ip_network(c.strip(), strict=False) for c in cidrs)

    def __contains__(self, host: object) -> bool:
        if not isinstance(host, str) or not host:
            return False
        try:
            addr = ipaddress.ip_address(host.strip().strip("[]"))
        except ValueError:
            return False
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
            addr = addr.ipv4_mapped
        return any(addr in n for n in self._nets)


@lru_cache(maxsize=16)
def trusted_networks(cidrs: tuple[str, ...]) -> TrustedNetworks:
    return TrustedNetworks(cidrs)


def _header(scope: Scope, name: bytes) -> str | None:
    values = [v.decode("latin-1") for k, v in scope.get("headers", ()) if k == name]
    return ",".join(values) if values else None


def forwarded_client(xff: str, trusted: TrustedNetworks) -> str | None:
    hops = [h.strip() for h in xff.split(",") if h.strip()]
    for hop in reversed(hops):
        if hop not in trusted:
            return hop
    return hops[0] if hops else None


class TrustedProxyMiddleware:
    def __init__(self, app: ASGIApp, trusted: Iterable[str]) -> None:
        self.app = app
        self.trusted = TrustedNetworks(trusted)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            client = scope.get("client")
            peer = client[0] if client else None
            scope[PEER_KEY] = peer
            if peer in self.trusted:
                xff = _header(scope, b"x-forwarded-for")
                host = forwarded_client(xff, self.trusted) if xff else None
                if host:
                    scope["client"] = (host, 0)
                proto = _header(scope, b"x-forwarded-proto")
                if proto:
                    last = proto.split(",")[-1].strip().lower()  # giá trị do proxy gần nhất đặt
                    if last in ("http", "https"):
                        ws = scope["type"] == "websocket"
                        scope["scheme"] = {"http": "ws", "https": "wss"}[last] if ws else last
        await self.app(scope, receive, send)
