import hashlib
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
from argus_contracts import Behavior, DetectionEvent, EventState
from argus_contracts.ids import uuid7
from argus_edge.client import CoreClient
from argus_edge.store import Store
from argus_edge.uplink import Uplink

SESSION, ROOM = uuid.uuid4(), uuid.uuid4()


def ev(seq: int, behavior: Behavior = Behavior.V04_PHONE_USE) -> dict:
    e = DetectionEvent(
        event_id=uuid7(),
        edge_node="edge-t",
        seq=seq,
        session_id=SESSION,
        room_id=ROOM,
        behavior=behavior,
        state=EventState.ACTIVE,
        ts_start=datetime.now(UTC),
        confidence=0.9,
        log_lr=3.0,
    )
    return e.model_dump(mode="json", by_alias=True)


def test_seq_is_monotonic_and_survives_restart(tmp_path: Path) -> None:
    s = Store(tmp_path / "e.db")
    assert [s.next_seq() for _ in range(3)] == [1, 2, 3]
    s.close()
    assert Store(tmp_path / "e.db").next_seq() == 4


def test_outbox_idempotent_retry_and_dead_letter(tmp_path: Path) -> None:
    s = Store(tmp_path / "e.db")
    p = ev(1)
    assert s.put("event", p, ref=p["event_id"]) and not s.put("event", p, ref=p["event_id"])
    items = s.due("event", 10)
    assert len(items) == 1
    s.retry_later([items[0].id], "down")
    assert s.due("event", 10) == [] and s.pending("event") == 1
    assert len(s.due("event", 10, now=1e12)) == 1  # đến hạn sau backoff
    s.dead_letter([items[0].id], "bad")
    assert s.pending() == 0 and s.dead_count() == 1


class FakeCore:
    """Core giả lập qua httpx.MockTransport: kiểm soát lỗi mạng, 4xx, kho S3."""

    def __init__(self) -> None:
        self.down = False
        self.bad_ids: set[str] = set()
        self.received: list[dict] = []
        self.objects: dict[str, bytes] = {}
        self.evidence: dict[str, dict] = {}

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("offline", request=req)
        path = req.url.path
        if path == "/api/v1/edge/events":
            body = json.loads(req.content)
            if any(e["event_id"] in self.bad_ids for e in body["events"]):
                return httpx.Response(422, json={"detail": "sai lược đồ"})
            self.received += body["events"]
            return httpx.Response(
                200,
                json={
                    "accepted": len(body["events"]),
                    "duplicates": 0,
                    "rejected": 0,
                    "incidents_created": 1,
                    "incidents_updated": 0,
                    "suppressed": 0,
                    "reasons": {},
                },
            )
        if path == "/api/v1/edge/evidence/presign":
            body = json.loads(req.content)
            eid = str(uuid.uuid4())
            key = "org/x/session/{}/{}/{}".format(body["session_id"], body["kind"], eid)
            self.evidence[eid] = {"key": key, **body}
            return httpx.Response(
                200,
                json={
                    "evidence_id": eid,
                    "storage_key": key,
                    "upload_url": "http://s3.local/" + key,
                    "headers": {"Content-Type": body["content_type"]},
                },
            )
        if req.url.host == "s3.local" and req.method == "PUT":
            self.objects[path.lstrip("/")] = req.content
            return httpx.Response(200)
        if path.endswith("/complete"):
            eid = path.split("/")[-2]
            meta = self.evidence[eid]
            ok = hashlib.sha256(self.objects[meta["key"]]).hexdigest() == meta["sha256"]
            return httpx.Response(
                200, json={"evidence_id": eid, "status": "VERIFIED" if ok else "FAILED"}
            )
        if path == "/api/v1/edge/whoami":
            self.probes = getattr(self, "probes", 0) + 1
            return httpx.Response(200, json={"name": "edge-t"})
        return httpx.Response(404)


def make(tmp_path: Path) -> tuple[FakeCore, Store, Uplink]:
    core = FakeCore()
    client = CoreClient("http://core.local", "edge_key", transport=httpx.MockTransport(core))
    store = Store(tmp_path / "e.db")
    return core, store, Uplink(client, store, "edge-t", batch_max=50)


def test_offline_then_online_delivers_everything_exactly_once(tmp_path: Path) -> None:
    core, store, up = make(tmp_path)
    for i in range(120):
        p = ev(i + 1)
        store.put("event", p, ref=p["event_id"])
    core.down = True
    up.run_once()
    assert not up.online and store.pending("event") == 120 and core.received == []
    up.run_once()  # vẫn mất kết nối, chưa tới chu kỳ thăm dò ⇒ giữ backoff, không gửi lại cả hàng đợi
    assert not up.online and core.received == [] and getattr(core, "probes", 0) == 0
    core.down = False
    up._last_probe = 0.0  # đến chu kỳ thăm dò (5 s) — không chờ thật trong kiểm thử
    up.run_once()  # thăm dò thành công ⇒ đặt lại backoff ⇒ gửi bù ngay trong cùng chu kỳ
    assert up.online and store.pending("event") == 0 and core.probes == 1
    assert len(core.received) == 120 and len({e["event_id"] for e in core.received}) == 120
    assert [e["seq"] for e in core.received] == list(range(1, 121))


def test_bad_event_is_isolated_not_the_whole_batch(tmp_path: Path) -> None:
    core, store, up = make(tmp_path)
    payloads = [ev(i + 1) for i in range(5)]
    core.bad_ids.add(payloads[2]["event_id"])
    for p in payloads:
        store.put("event", p, ref=p["event_id"])
    up.run_once()
    assert len(core.received) == 4 and store.dead_count() == 1 and store.pending() == 0


def test_evidence_upload_then_single_followup_event_with_all_refs(tmp_path: Path) -> None:
    core, store, up = make(tmp_path)
    clip, still = tmp_path / "a.mp4", tmp_path / "a.jpg"
    clip.write_bytes(b"\x00" * 2048)
    still.write_bytes(b"\xff\xd8" + b"\x01" * 500)
    tpl = ev(0)
    tpl["state"] = "UPDATED"
    now = datetime.now(UTC).isoformat()
    for path, kind, mime in ((still, "frame", "image/jpeg"), (clip, "clip", "video/mp4")):
        data = path.read_bytes()
        store.add_evidence(
            grp="g1",
            path=path,
            kind=kind,
            content_type=mime,
            sha256=hashlib.sha256(data).hexdigest(),
            size=len(data),
            session_id=str(SESSION),
            camera_id="cam-1",
            captured_from=now,
            captured_to=now,
            followup=tpl,
            subject_box=[0.1, 0.2, 0.5, 0.9] if kind == "frame" else None,
        )
    up.run_once()  # tải lên + xác minh, rồi xếp hàng sự kiện kèm bằng chứng
    sent = {m["kind"]: m for m in core.evidence.values()}
    assert (
        sent["frame"]["subject_box"] == [0.1, 0.2, 0.5, 0.9] and "subject_box" not in sent["clip"]
    )
    up.run_once()  # gửi sự kiện kèm bằng chứng
    assert up.stats["evidence_verified"] == 2 and store.evidence_pending() == 0
    assert (
        not clip.exists() and not still.exists()
    )  # Core đã xác minh ⇒ xóa bản cục bộ, đĩa Edge không đầy dần
    follow = [e for e in core.received if e["evidence"]]
    assert len(follow) == 1 and follow[0]["state"] == "UPDATED"
    assert sorted(r["type"] for r in follow[0]["evidence"]) == ["clip", "frame"]
    assert all(r["storage_key"] in core.objects for r in follow[0]["evidence"])


def test_evidence_group_from_all_angles_is_atomic(tmp_path: Path) -> None:
    """Clip của mọi góc quay vào hàng đợi trong MỘT giao dịch ⇒ đúng một sự kiện kèm theo, mang đủ các góc."""
    from argus_edge.store import NewEvidence

    core, store, up = make(tmp_path)
    tpl = ev(0)
    tpl["state"] = "UPDATED"
    now = datetime.now(UTC).isoformat()
    items = []
    for cam in ("cam-front", "cam-back", "cam-side"):
        path = tmp_path / f"{cam}.mp4"
        path.write_bytes(cam.encode() * 300)
        data = path.read_bytes()
        items.append(
            NewEvidence(
                "g2",
                path,
                "clip",
                "video/mp4",
                hashlib.sha256(data).hexdigest(),
                len(data),
                str(SESSION),
                cam,
                now,
                now,
                tpl,
            )
        )
    assert len(set(store.add_evidence_group(items))) == 3
    up.run_once()
    up.run_once()
    follow = [e for e in core.received if e["evidence"]]
    assert len(follow) == 1
    assert sorted(r["camera_id"] for r in follow[0]["evidence"]) == [
        "cam-back",
        "cam-front",
        "cam-side",
    ]


def test_store_migrates_old_evidence_table(tmp_path: Path) -> None:
    """Cơ sở dữ liệu Edge tạo trước P6.5 (chưa có cột subject_box) được nâng cấp tại chỗ, dữ liệu cũ đọc được."""
    import re
    import sqlite3

    from argus_edge.store import SCHEMA, Store

    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript(re.sub(r",\s*subject_box TEXT[^\n]*", "", SCHEMA))  # lược đồ trước P6.5
    assert "subject_box" not in {r[1] for r in con.execute("PRAGMA table_info(evidence)")}
    con.execute(
        "INSERT INTO evidence(grp, path, kind, content_type, sha256, size, session_id, camera_id, captured_from, captured_to, followup, next_try) "
        "VALUES('g', 'x.jpg', 'frame', 'image/jpeg', ?, 1, 's', NULL, 't', 't', '{}', 0)",
        ("0" * 64,),
    )
    con.commit()
    con.close()
    store = Store(db)
    items = store.due_evidence()
    assert len(items) == 1 and items[0].subject_box is None


def test_low_disk_threshold(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from argus_edge.agent import EdgeAgent

    agent = SimpleNamespace(
        settings=SimpleNamespace(data_dir=tmp_path, evidence_min_free_mb=10**12)
    )
    assert isinstance(EdgeAgent.low_disk_mb(agent), int)  # type: ignore[arg-type]  # ngưỡng cực lớn ⇒ coi như sắp đầy
    agent.settings.evidence_min_free_mb = 0
    assert EdgeAgent.low_disk_mb(agent) is None  # type: ignore[arg-type]


def test_backlog_flushes_when_new_traffic_reconnects(tmp_path: Path) -> None:
    """Sự kiện mới đến liên tục: lô mới gửi được ⇒ hàng đợi cũ (đang chờ backoff mũ) được gửi bù ngay, không đợi tới 300 s."""
    core, store, up = make(tmp_path)
    for i in range(30):
        p = ev(i + 1)
        store.put("event", p, ref=p["event_id"])
    core.down = True
    up.run_once()
    assert (
        not up.online and store.pending("event") == 30 and store.due("event", 100) == []
    )  # đều đang chờ backoff
    core.down = False
    up._last_probe = 1e18  # chưa tới chu kỳ thăm dò: chỉ có lưu lượng mới báo hiệu kết nối trở lại
    p = ev(31)
    store.put("event", p, ref=p["event_id"])
    up.run_once()
    assert (
        up.online
        and store.pending("event") == 0
        and len({e["event_id"] for e in core.received}) == 31
    )
