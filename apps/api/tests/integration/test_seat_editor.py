"""Trình kéo-thả sơ đồ ghế (P3.5): lưu vị trí chỉnh tay; chặn ghế chồng nhau, ra ngoài phòng, ghế của phòng khác;
khóa sơ đồ khi phòng đã có ca xếp chỗ."""

from types import SimpleNamespace

import httpx

from tests.integration.conftest import login, ok
from tests.integration.helpers import build_exam


async def _room(client: httpx.AsyncClient, admin: dict[str, str], site_id: str, code: str) -> dict:
    room = ok(
        await client.post(
            "/api/v1/rooms",
            headers=admin,
            json={"site_id": site_id, "code": code, "name": f"Phòng {code}"},
        )
    )
    ok(
        await client.put(
            f"/api/v1/rooms/{room['id']}/layout", headers=admin, json={"rows": 2, "cols": 3}
        )
    )
    return ok(await client.get(f"/api/v1/rooms/{room['id']}", headers=admin))


async def test_drag_seats_and_guards(client: httpx.AsyncClient, org: SimpleNamespace) -> None:
    admin = await login(client, org.code, "admin")
    site = ok(
        await client.post("/api/v1/sites", headers=admin, json={"code": "CS9", "name": "Cơ sở 9"})
    )
    room = await _room(client, admin, site["id"], "B201")
    other = await _room(client, admin, site["id"], "B202")
    seats = ok(await client.get(f"/api/v1/rooms/{room['id']}/seats", headers=admin))
    by = {s["label"]: s for s in seats}
    url = f"/api/v1/rooms/{room['id']}/seat-positions"

    out = ok(
        await client.put(
            url,
            headers=admin,
            json={
                "seats": [{"id": by["A1"]["id"], "x_m": 0.6, "y_m": 1.25, "orientation_deg": 80}]
            },
        )
    )
    assert len(out) == 6
    a1 = next(s for s in out if s["label"] == "A1")
    assert (a1["x_m"], a1["y_m"], a1["orientation_deg"]) == (0.6, 1.25, 80)
    assert ok(await client.get(f"/api/v1/rooms/{room['id']}/seats", headers=admin)) == out

    def bad(body: dict) -> httpx.Response:
        return client.put(url, headers=admin, json=body)  # type: ignore[return-value]

    # Chồng lên A2 (cách 0,1 m) ⇒ 422, nêu đúng hai ghế
    r = await bad(
        {"seats": [{"id": by["A1"]["id"], "x_m": by["A2"]["x_m"] + 0.1, "y_m": by["A2"]["y_m"]}]}
    )
    assert r.status_code == 422 and "A1" in r.json()["detail"] and "A2" in r.json()["detail"]
    # Ra ngoài phòng
    r = await bad({"seats": [{"id": by["A1"]["id"], "x_m": room["width_m"] + 1, "y_m": 1.0}]})
    assert r.status_code == 422
    # Một ghế hai lần; ghế của phòng khác
    r = await bad({"seats": [{"id": by["A1"]["id"], "x_m": 0.6, "y_m": 1.25}] * 2})
    assert r.status_code == 422
    foreign = ok(await client.get(f"/api/v1/rooms/{other['id']}/seats", headers=admin))[0]
    r = await bad({"seats": [{"id": foreign["id"], "x_m": 1.0, "y_m": 1.0}]})
    assert r.status_code == 422
    # Hoán đổi hai ghế trong một lần lưu (vị trí cuối không chồng nhau) ⇒ hợp lệ
    out = ok(
        await client.put(
            url,
            headers=admin,
            json={
                "seats": [
                    {"id": by["B1"]["id"], "x_m": by["B2"]["x_m"], "y_m": by["B2"]["y_m"]},
                    {"id": by["B2"]["id"], "x_m": by["B1"]["x_m"], "y_m": by["B1"]["y_m"]},
                ]
            },
        )
    )
    b1 = next(s for s in out if s["label"] == "B1")
    assert (b1["x_m"], b1["y_m"]) == (by["B2"]["x_m"], by["B2"]["y_m"])
    # Không có quyền quản trị tổ chức ⇒ 403
    gt = await login(client, org.code, "gt1")
    r = await client.put(
        url, headers=gt, json={"seats": [{"id": by["A1"]["id"], "x_m": 1, "y_m": 1}]}
    )
    assert r.status_code == 403


async def test_layout_locked_once_seats_are_assigned(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    ex = await build_exam(client, org, candidates=4, rows=2, cols=3)
    seat = ex.plan["rooms"][0]["seats"][0]
    r = await client.put(
        f"/api/v1/rooms/{ex.room['id']}/seat-positions",
        headers=ex.admin,
        json={"seats": [{"id": seat["seat_id"], "x_m": 0.6, "y_m": 0.6}]},
    )
    assert r.status_code == 409
