"""TrustedProxyMiddleware: chỉ tin X-Forwarded-* từ proxy khai báo, luôn giữ IP kết nối trực tiếp."""

from __future__ import annotations

from typing import Any

from argus_api.security.proxy import (
    PEER_KEY,
    TrustedNetworks,
    TrustedProxyMiddleware,
    forwarded_client,
)

CADDY = "10.0.0.5"


async def _through(**scope: Any) -> dict[str, Any]:
    seen: dict[str, Any] = {}

    async def app(sc: dict[str, Any], receive: Any, send: Any) -> None:
        seen.update(sc)

    base = {"type": "http", "client": (CADDY, 41000), "scheme": "http", "headers": []}
    await TrustedProxyMiddleware(app, ["10.0.0.5/32"])({**base, **scope}, None, None)  # type: ignore[arg-type]
    return seen


async def test_trusted_proxy_sets_real_client_and_scheme() -> None:
    s = await _through(
        headers=[(b"x-forwarded-for", b"6.6.6.6, 192.168.1.20"), (b"x-forwarded-proto", b"https")]
    )
    # "6.6.6.6" do máy khách tự chèn (bên trái) — lấy địa chỉ ngoài cùng bên phải mà proxy thêm vào
    assert s["client"] == ("192.168.1.20", 0) and s["scheme"] == "https"
    assert s[PEER_KEY] == CADDY


async def test_untrusted_peer_cannot_spoof_forwarded_headers() -> None:
    s = await _through(
        client=("192.168.1.20", 5000),
        headers=[(b"x-forwarded-for", b"10.0.0.5"), (b"x-forwarded-proto", b"https")],
    )
    assert s["client"] == ("192.168.1.20", 5000) and s["scheme"] == "http"
    assert s[PEER_KEY] == "192.168.1.20"


async def test_websocket_scheme_and_missing_client() -> None:
    s = await _through(type="websocket", scheme="ws", headers=[(b"x-forwarded-proto", b"https")])
    assert s["scheme"] == "wss"
    s = await _through(client=None, headers=[(b"x-forwarded-for", b"1.2.3.4")])
    assert s[PEER_KEY] is None and s["client"] is None


def test_trusted_networks_and_chain() -> None:
    nets = TrustedNetworks(["10.0.0.0/24", "::1/128"])
    assert "10.0.0.9" in nets and "::ffff:10.0.0.9" in nets and "::1" in nets
    assert "10.0.1.1" not in nets and "rác" not in nets and None not in nets and "" not in nets
    assert forwarded_client("1.1.1.1, 10.0.0.7, 10.0.0.5", nets) == "1.1.1.1"
    assert (
        forwarded_client("10.0.0.8, 10.0.0.7", nets) == "10.0.0.8"
    )  # cả chuỗi là proxy ⇒ lấy bên trái
