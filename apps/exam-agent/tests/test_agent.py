"""Tác tử kiểm tra máy thi: báo theo cạnh, nhắc lại định kỳ, chỉ gửi siêu dữ liệu tối thiểu."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest
from argus_exam_agent import __version__
from argus_exam_agent.agent import IntegrityAgent, PrintSender, TelemetrySender
from argus_exam_agent.cli import token_from
from argus_exam_agent.probes import Snapshot, SystemProbe
from argus_exam_agent.rules import load_rules, normalize


class FakeProbe:
    def __init__(self, vm: str | None = None) -> None:
        self.vm = vm
        self.state = Snapshot(frozenset({"explorer", "chrome", "code"}), 1, False, 100)

    def snapshot(self) -> Snapshot:
        return self.state

    def vm_marker(self) -> str | None:
        return self.vm

    def set(self, **kw: object) -> None:
        d = {
            "processes": self.state.processes,
            "monitors": self.state.monitors,
            "remote_session": self.state.remote_session,
            "clipboard_seq": self.state.clipboard_seq,
            **kw,
        }
        self.state = Snapshot(**d)  # type: ignore[arg-type]


def kinds(events: list[dict]) -> list[str]:
    return [e["kind"] for e in events if e["kind"] != "heartbeat"]


def test_edge_triggered_reports_and_reminders() -> None:
    probe = FakeProbe(vm="vmware")
    agent = IntegrityAgent(PrintSender(), probe, reminder_s=600)
    first = agent.check(now=1000.0)
    assert kinds(first) == ["vm_detected"] and first[0]["data"]["marker"] == "vmware"
    assert any(e["kind"] == "heartbeat" for e in first)

    probe.set(processes=probe.state.processes | {"ultraviewer_desktop", "zalo"})
    ev = agent.check(now=1005.0)
    assert sorted(kinds(ev)) == ["blacklisted_process", "remote_desktop"]
    data = {e["data"]["process"]: e["data"] for e in ev if e["kind"] != "heartbeat"}
    assert (
        data["zalo"]["category"] == "communication"
        and data["ultraviewer_desktop"]["repeat"] is False
    )
    assert agent.check(now=1010.0) == []  # vẫn còn nhưng chưa tới hạn nhắc lại
    again = agent.check(now=1606.0)
    assert sorted(kinds(again)) == ["blacklisted_process", "remote_desktop"] and all(
        e["data"]["repeat"] for e in again if e["kind"] != "heartbeat"
    )

    probe.set(processes=frozenset({"explorer"}))  # tắt hết
    assert kinds(agent.check(now=1610.0)) == []
    probe.set(processes=frozenset({"explorer", "zalo"}))  # mở lại ⇒ báo ngay
    assert kinds(agent.check(now=1615.0)) == ["blacklisted_process"]


def test_monitors_remote_session_and_clipboard_counts_only() -> None:
    probe = FakeProbe()
    agent = IntegrityAgent(PrintSender(), probe, clipboard_report_s=60)
    agent.check(now=0.0)
    probe.set(monitors=2, remote_session=True, clipboard_seq=103)
    ev = agent.check(now=5.0)
    assert sorted(kinds(ev)) == ["copy", "multi_screen", "remote_desktop"]
    copy = next(e for e in ev if e["kind"] == "copy")
    assert copy["data"] == {
        "source": "exam_agent",
        "client_version": f"agent-{__version__}",
        "clipboard_changes": 3,
    }
    assert next(e for e in ev if e["kind"] == "multi_screen")["data"]["monitors"] == 2
    probe.set(clipboard_seq=104)
    assert kinds(agent.check(now=10.0)) == []  # gom tối đa mỗi phút
    assert kinds(agent.check(now=70.0)) == ["copy"]
    # Mọi sự kiện chỉ chứa giá trị phẳng, nhỏ (đúng giới hạn của API telemetry)
    for e in ev:
        assert len(json.dumps(e["data"])) < 2048 and all(
            isinstance(v, (str, int, float, bool)) for v in e["data"].values()
        )


def test_rules_override_and_normalize(tmp_path: Path) -> None:
    assert normalize(r"C:\Program Files\OBS\obs64.EXE") == "obs64"
    f = tmp_path / "rules.json"
    f.write_text(
        json.dumps({"lab_tools": {"kind": "blacklisted_process", "processes": ["Calc.exe"]}}),
        "utf-8",
    )
    rules = load_rules(f)
    assert "calc" in rules["lab_tools"][1] and "remote_control" in rules
    f.write_text(json.dumps({"x": {"kind": "delete_disk", "processes": []}}), "utf-8")
    with pytest.raises(ValueError):
        load_rules(f)


def test_token_from_link_or_raw_jwt() -> None:
    jwt = "aaa.bbb.ccc"
    assert token_from(f"https://thi.truong.edu.vn/exam#t={jwt}") == jwt
    assert token_from(f"  {jwt}\n") == jwt
    assert token_from("không phải token") is None


def test_sender_keeps_events_when_offline_and_stops_on_401() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(len(json.loads(request.content)["events"]))
        if len(calls) == 1:
            raise httpx.ConnectError("mất mạng")
        return httpx.Response(200 if len(calls) == 2 else 401, json={"received": calls[-1]})

    s = TelemetrySender("http://core.test", "tok")
    s._client = httpx.Client(base_url="http://core.test", transport=httpx.MockTransport(handler))
    s.send([{"kind": "heartbeat"}])  # mất mạng ⇒ giữ lại
    s.send([{"kind": "copy"}])  # gửi cả 2
    assert calls == [1, 2]
    with pytest.raises(PermissionError):
        s.send([{"kind": "heartbeat"}])


@pytest.mark.skipif(sys.platform != "win32", reason="đầu dò Win32")
def test_system_probe_runs_on_this_machine() -> None:
    p = SystemProbe()
    snap = p.snapshot()
    assert len(snap.processes) > 10  # chỉ kiểm tra số lượng, không in tên tiến trình của máy
    assert snap.monitors is not None and snap.monitors >= 1
    assert snap.remote_session in (True, False) and isinstance(snap.clipboard_seq, int)
    assert p.vm_marker() is None or isinstance(p.vm_marker(), str)
