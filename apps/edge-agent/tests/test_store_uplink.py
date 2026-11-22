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
                json={"accepted": len(body["events"]), "duplicates": 0, "rejected": 0, "incidents_created": 1, "incidents_updated": 0, "suppressed": 0, "reasons": {}},
            )
        if path == "/api/v1/edge/evidence/presign":
            body = json.loads(req.content)
            eid = str(uuid.uuid4())
            key = "org/x/session/{}/{}/{}".format(body["session_id"], body["kind"], eid)
            self.evidence[eid] = {"key": key, **body}
            return httpx.Response(
                200,
                json={"evidence_id": eid, "storage_key": key, "upload_url": "http://s3.local/" + key, "headers": {"Content-Type": body["content_type"]}},
            )
        if req.url.host == "s3.local" and req.method == "PUT":
            self.objects[path.lstrip("/")] = req.content
            return httpx.Response(200)
        if path.endswith("/complete"):
            eid = path.split("/")[-2]
            meta = self.evidence[eid]
            ok = hashlib.sha256(self.objects[meta["key"]]).hexdigest() == meta["sha256"]
            return httpx.Response(200, json={"evidence_id": eid, "status": "VERIFIED" if ok else "FAILED"})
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
    core.down = False
    store._db.execute("UPDATE outbox SET next_try=0")  # bỏ qua thời gian chờ backoff trong kiểm thử
    up.run_once()
    assert up.online and store.pending("event") == 0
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
        )
    up.run_once()  # tải lên + xác minh, rồi xếp hàng sự kiện kèm bằng chứng
    up.run_once()  # gửi sự kiện kèm bằng chứng
    assert up.stats["evidence_verified"] == 2 and store.evidence_pending() == 0
    follow = [e for e in core.received if e["evidence"]]
    assert len(follow) == 1 and follow[0]["state"] == "UPDATED"
    assert sorted(r["type"] for r in follow[0]["evidence"]) == ["clip", "frame"]
    assert all(r["storage_key"] in core.objects for r in follow[0]["evidence"])
