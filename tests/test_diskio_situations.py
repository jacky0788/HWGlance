"""高寫入狀況的判斷（SPEC D38）：假的時間、假的讀數，不碰真的程式與硬碟。"""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime

import pytest

from hwglance.diskio.situations import classify_hour, find_bursts, kind_of, periodic, steady
from hwglance.diskio.store import DiskIoStore
from hwglance.diskio.tracker import GB, MB, DiskReading, ProcessReading, Tracker, day_at, empty_day, rate_delta
from hwglance.settings import DiskIoSettings
from hwglance.system import process_name

NOW = datetime(2026, 12, 18, 12).timestamp()
SSD = DiskReading("/nvme/910", "測試 NVMe", "nvme", 0, 0, capacity=1000)


def run(tracker, programs, *, start=NOW, duration=3600, disk=SSD, idle=False):
    """programs：{ProcessReading: 每秒寫入量的函式(經過秒數)}；硬碟的寫入速度＝所有程式相加。"""
    counts = {p: 0.0 for p in programs}
    tracker.add_disks(start, [replace(disk, write_rate=0)], [])
    tracker.add_processes(start, list(programs), idle)
    for seconds in range(10, duration + 1, 10):
        stamp = start + seconds
        speed = 0.0
        for p, rate in programs.items():
            value = rate(seconds)
            counts[p] += value * 10
            speed += value
        readings = [replace(disk, write_rate=speed)]
        tracker.add_disks(stamp, readings, rate_delta(stamp - 10, stamp, readings))
        tracker.add_processes(stamp, [replace(p, write=round(counts[p])) for p in programs], idle)
    return start + duration


def window(begin, end, rate):
    return lambda s: rate if begin < s <= end else 0


def hour(tracker, at, settings=None, memory_load=None):
    return tracker.reports(at, settings or DiskIoSettings(), None, memory_load)[0]["1h"]


def test_update_burst_with_background_noise_is_not_a_warning():
    # 2026-12-18 真機：TiWorker 7 分鐘 7.9 GB＋svchost 2 分鐘 3.1 GB，Chrome 等零星寫入湊滿 51 分鐘
    tracker = Tracker(NOW)
    tracker.services = {921: ("wuauserv",)}
    programs = {
        ProcessReading(920, 1, "TiWorker.exe", 0, 0): window(600, 1020, 7.9 * GB / 420),
        ProcessReading(921, 1, "svchost.exe", 0, 0): window(1200, 1320, 3.1 * GB / 120),
        ProcessReading(922, 1, "chrome.exe", 0, 0): lambda s: 0.25 * MB,      # 每分鐘 15 MB，60 分鐘都「在寫」
    }
    at = run(tracker, programs)
    result = hour(tracker, at)
    disk = result["disks"][0]
    assert disk["windows"]["1h"]["activeMinutes"] == 60 and disk["windows"]["1h"]["write"] > 10 * GB
    assert disk["level"] == "ok" and result["level"] == "ok"
    assert [s["kind"] for s in disk["situations"]] == ["update"]
    assert "TiWorker" in disk["reasons"][0] and "Windows 安裝更新時會這樣" in disk["reasons"][0]
    assert [w["name"] for w in disk["writers"]][:2] == ["TiWorker", "svchost"]
    rows = {row["exe"]: row for row in result["processes"]}
    assert rows["svchost.exe"]["category"] == "update" and rows["TiWorker.exe"]["category"] == "update"
    assert tracker.alerts(at, DiskIoSettings(), result["disks"], result["processes"], result["patterns"]) == []


@pytest.mark.parametrize(("exe", "kind"), [("steam.exe", "install"), ("Setup_Game.exe", "install"),
                                           ("explorer.exe", "copy"), ("backup.exe", "burst")])
def test_burst_kinds(exe, kind):
    tracker = Tracker(NOW)
    at = run(tracker, {ProcessReading(930, 1, exe, 0, 0): window(300, 900, 30 * MB)})
    disk = hour(tracker, at)["disks"][0]
    assert disk["level"] == "ok" and [s["kind"] for s in disk["situations"]] == [kind]
    assert "不算長時間大量寫入" in disk["reasons"][0]


def test_sustained_one_many_and_hot():
    tracker = Tracker(NOW)
    at = run(tracker, {ProcessReading(940, 1, "logger.exe", 0, 0): lambda s: 5 * MB}, idle=True)
    result = hour(tracker, at)
    disk = result["disks"][0]
    assert disk["level"] == "warn" and disk["situations"][0]["kind"] == "sustained-one"
    assert "主要是 logger 在寫" in disk["reasons"][0] and "閒置時也在寫" in disk["reasons"][0]
    assert result["processes"][0]["level"] == "hot" and result["processes"][0]["steady"] == pytest.approx(18 * GB, rel=0.01)

    tracker = Tracker(NOW)
    many = {ProcessReading(950 + i, 1, f"app{i}.exe", 0, 0): (lambda s: 1 * MB) for i in range(4)}
    at = run(tracker, many)
    disk = hour(tracker, at)["disks"][0]
    assert disk["level"] == "warn" and disk["situations"][0]["kind"] == "sustained-many"

    tracker = Tracker(NOW)
    at = run(tracker, {ProcessReading(960, 1, "logger.exe", 0, 0): lambda s: 20 * MB})
    assert hour(tracker, at)["disks"][0]["level"] == "hot"


def test_burst_does_not_lift_process_level():
    # 前 8 分鐘每秒 50 MB（24 GB），之後每秒 0.1 MB：以前算「60 分鐘在寫、24 GB」→ 警告，現在持續寫入很少
    tracker = Tracker(NOW)
    at = run(tracker, {ProcessReading(965, 1, "sync.exe", 0, 0): lambda s: 50 * MB if s <= 480 else 0.1 * MB})
    row = hour(tracker, at)["processes"][0]
    assert row["write"] > 24 * GB and row["level"] == "ok"


@pytest.mark.parametrize(("load", "kind"), [(95.0, "paging"), (50.0, "sustained-system"), (None, "sustained-system")])
def test_system_writer_paging_or_cache(load, kind):
    tracker = Tracker(NOW)
    at = run(tracker, {ProcessReading(4, 1, "System", 0, 0): lambda s: 5 * MB})
    disk = hour(tracker, at, memory_load=load)["disks"][0]
    assert disk["situations"][0]["kind"] == kind and disk["level"] == "warn"
    if kind == "paging":
        assert "95%" in disk["reasons"][0]


def test_today_over_budget():
    tracker = Tracker(NOW)
    small = replace(SSD, capacity=100)            # 預設 30 TBW → 每天約 16.4 GB
    at = run(tracker, {ProcessReading(970, 1, "copy.exe", 0, 0): window(60, 960, 25 * MB)}, disk=small)
    disk = hour(tracker, at)["disks"][0]
    kinds = [s["kind"] for s in disk["situations"]]
    assert "today" in kinds and disk["level"] == "warn"
    assert any("今天已經寫了" in reason for reason in disk["reasons"])


def test_find_bursts_and_periodic():
    first = 1000
    writes = {m: 100 * MB for m in range(1010, 1020)}       # 1 GB
    writes.update({m: 300 * MB for m in range(1040, 1044)})  # 中間停 1 分鐘還算同一段
    writes.update({m: 300 * MB for m in range(1045, 1048)})
    writes.update({m: 500 * MB for m in range(1000, 1005)})  # 貼著視窗起點：不記
    writes.update({m: 500 * MB for m in range(1057, 1060)})  # 還沒結束：不記
    assert find_bursts(writes, first, 1060) == [(1010, 1019, 1 * GB), (1040, 1047, 2.1 * GB)]
    assert periodic([0, 180, 360]) == 180
    assert periodic([0, 180, 365, 540]) == 180
    assert periodic([0, 180]) is None                       # 次數不夠
    assert periodic([0, 30, 300]) is None                   # 間隔差太多
    assert periodic([0, 10, 20, 30]) is None                # 太密，算持續寫入


def test_bursts_recorded_once_and_periodic_alert_once():
    tracker = Tracker(NOW)
    backup = ProcessReading(980, 1, "powershell.exe", 0, 0)
    at = run(tracker, {backup: window(600, 1080, 4 * GB / 480)})
    for _ in range(2):                                      # monitor 一輪可能算兩次
        hour(tracker, at)
    bursts = tracker.days[day_at(at)]["bursts"]
    assert len(bursts) == 1 and bursts[0][0] == "powershell.exe" and bursts[0][4] == pytest.approx(4 * GB, rel=0.01)
    start = bursts[0][2]
    bursts += [["powershell.exe", "powershell.exe", start - 360, start - 352, 4 * GB],
               ["powershell.exe", "powershell.exe", start - 180, start - 172, 4 * GB]]
    result = hour(tracker, at)
    assert [(p["exe"], p["count"], p["intervalMinutes"], p["level"]) for p in result["patterns"]] == [
        ("powershell.exe", 3, 180, "warn")]
    assert result["level"] == "warn"
    messages = tracker.alerts(at, DiskIoSettings(), result["disks"], result["processes"], result["patterns"])
    assert messages == ["powershell：今天已經 3 次短時間大量寫入，每次約 4.0 GB、大約每 180 分鐘一次（像排程的備份或同步）。"]
    again = tracker.alerts(at + 10, DiskIoSettings(), result["disks"], result["processes"], result["patterns"])
    assert again == [] and tracker.days[day_at(at)]["alerts"][0]["kind"] == "periodic"
    ignored = hour(tracker, at, DiskIoSettings(ignore=("powershell.exe",)))
    assert ignored["patterns"][0]["level"] == "ok" and ignored["patterns"][0]["ignored"]


def test_store_reads_old_files_and_keeps_bursts(tmp_path):
    store = DiskIoStore(tmp_path)
    day = day_at(NOW)
    old = {key: value for key, value in empty_day().items() if key != "bursts"}
    (tmp_path / f"{day.isoformat()}.json").write_text(json.dumps(old), encoding="utf-8")
    assert store.load(day)["bursts"] == []
    data = {**empty_day(), "bursts": [["a.exe", "a.exe", 1, 9, 2 * GB]],
            "alerts": [{"time": NOW, "kind": "periodic", "id": "a.exe", "name": "a.exe", "level": "warn", "text": "x"}]}
    store.save(day, data)
    assert store.load(day)["bursts"] == [["a.exe", "a.exe", 1, 9, 2 * GB]]
    (tmp_path / f"{day.isoformat()}.json").write_text(json.dumps({**data, "bursts": [["a.exe", 1]]}), encoding="utf-8")
    assert store.load(day) is None


def test_kind_of_and_steady():
    assert kind_of("svchost.exe", ("DoSvc",)) == "update"
    assert kind_of("svchost.exe", ("Appinfo",)) is None
    assert kind_of("svchost.exe") is None                   # svchost 本身名字有「s」不算安裝程式
    assert kind_of("MsiExec.exe") == "install" and kind_of("7zG.exe") == "copy"
    assert steady([10.0] * 30) == 0                          # 只有一半的分鐘在寫：中位數 0（補零到 60 分鐘）
    assert steady([10.0] * 31) == 600
    assert classify_hour([0.0] * 60, [], 4, 20) is None


def test_svchost_name_shows_service():
    table = {500: ("svchost.exe", 4), 501: ("svchost.exe", 4)}
    info = lambda pid: ("C:/Windows/System32/svchost.exe", None)
    services = {500: [("wuauserv", "Windows Update")], 501: [("Foo", "Foo Service"), ("Bar", "Bar Service")]}
    assert process_name(500, table, 1, info, services) == "svchost（Windows Update）"
    assert process_name(501, table, 1, info, services) == "svchost（Foo Service 等 2 個服務）"
    assert process_name(500, table, 1, info) == "svchost"


def test_same_name_programs_become_one_row_and_flagged_ones_show_in_every_range():
    # SPEC D44：Chrome、Discord 有好幾個程序，排行合成一列；要注意的程式不管選哪個時間範圍都拿得到
    tracker = Tracker(NOW)
    programs = {
        ProcessReading(930, 1, "chat.exe", 0, 0): lambda s: 3 * MB,
        ProcessReading(931, 1, "chat.exe", 0, 0): lambda s: 0.5 * MB,
        ProcessReading(932, 1, "idle.exe", 0, 0): lambda s: 100,
        ProcessReading(933, 1, "steam.exe", 0, 0): window(600, 900, 10 * MB),
    }
    at = run(tracker, programs)
    views, recent = tracker.reports(at, DiskIoSettings())
    assert len(recent) == 4                                                      # 通知照舊一個程序一個程序判斷
    rows = {row["name"]: row for row in views["1h"]["processes"]}
    chat = rows["chat"]
    assert chat["count"] == 2 and chat["write"] == pytest.approx(3.5 * MB * 3600, rel=0.01)
    assert chat["activeMinutes"] == 60 and chat["level"] == "hot" and chat["key"] == "930:1"
    assert "count" not in rows["steam"] and rows["idle"]["reasons"] == []         # 沒什麼好說的就不說
    for span in ("1h", "today", "7d"):
        assert [row["key"] for row in views[span]["flagged"]] == ["930:1"]
    assert next(row for row in views["7d"]["processes"] if row["exe"] == "steam.exe")["category"] == "install"
    quiet = tracker.reports(at, DiskIoSettings(ignore=("chat.exe",)))[0]["1h"]
    assert quiet["flagged"] == [] and "ignored" in quiet["processes"][0]["flags"]
