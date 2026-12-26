"""用假的時間和讀數測讀寫監控，Windows 比對也只讀測試自己的計數。"""
from __future__ import annotations

import ctypes
import os
import statistics
import struct
import sys
import threading
import time
import tracemalloc
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from hwglance import paths
from hwglance.api.app import create_app
from hwglance.diskio.demo import DemoDiskIo
from hwglance.diskio.monitor import DiskIoMonitor
from hwglance.diskio.store import DiskIoStore
from hwglance.diskio.tracker import (GB, MB, DiskReading, ProcessReading, Tracker, day_at, empty_day,
                                     lifetime, rate_delta)
from hwglance.diskio.windows import WindowsProcessIo
from hwglance.sensors.demo import DemoSource, DRIVE_SMART
from hwglance.sensors.model import RawHardware, RawSensor
from hwglance.sensors.service import SensorService
from hwglance.settings import DiskIoSettings, SettingsStore, diskio_from, parse, to_json

NOW = datetime(2026, 12, 6, 12).timestamp()
SSD = DiskReading("/nvme/900", "測試 NVMe", "nvme", 0, 0, capacity=1000)
WRITER = ProcessReading(900, 1, "writer.exe", 0, 0)


def feed(tracker, *, start=NOW, duration=3600, speed=5 * MB, disks=(SSD,), process=WRITER, writing=3600):
    tracker.add_disks(start, [replace(disk, write_rate=0) for disk in disks], [])
    tracker.add_processes(start, [process], True)
    for seconds in range(10, duration + 1, 10):
        stamp = start + seconds
        readings = [replace(disk, write_rate=speed if seconds <= writing else 0) for disk in disks]
        tracker.add_disks(stamp, readings, rate_delta(stamp - 10, stamp, readings))
        tracker.add_processes(stamp, [replace(process, write=process.write + round(speed * min(seconds, writing)))], True)
    return start + duration


def report(tracker, at, settings=None, span="1h"):
    return tracker.reports(at, settings or DiskIoSettings())[0][span]


@pytest.mark.parametrize(("speed", "writing", "disk_level", "process_level"), [
    (100 * GB / 900, 900, "ok", "ok"),
    (5 * MB, 3600, "warn", "hot"),
    (20 * MB, 3600, "hot", "hot"),
])
def test_sustained_write(speed, writing, disk_level, process_level):
    tracker = Tracker(NOW)
    at = feed(tracker, speed=speed, writing=writing)
    result = report(tracker, at)
    disk, proc = result["disks"][0], result["processes"][0]
    assert result["state"] == "ok" and result["collectedMinutes"] == 60
    assert (disk["level"], proc["level"]) == (disk_level, process_level)
    assert disk["windows"]["1h"] == {"read": 0, "write": round(speed * writing), "activeMinutes": writing // 60}
    assert proc["activeMinutes"] == writing // 60
    if writing == 3600:
        assert "閒置時也在寫" in disk["reasons"][0]
        assert proc["idleShare"] == 1 and {"sustained", "idle"} <= set(proc["flags"])


@pytest.mark.parametrize("system", [ProcessReading(4, 1, "System", 0, 0),
                                    ProcessReading(5, 1, "Registry", 0, 0),
                                    ProcessReading(6, 1, "Memory Compression", 0, 0)])
def test_hdd_and_system_are_listed_without_warning(system):
    tracker = Tracker(NOW)
    hdd = replace(SSD, id="/hdd/903", media="hdd")
    at = feed(tracker, speed=20 * MB, disks=(SSD, hdd), process=system)
    result = report(tracker, at)
    assert result["disks"][0]["level"] == "hot"
    assert result["disks"][1]["level"] == "ok"
    assert result["processes"][0]["level"] == "ok"
    assert "system" in result["processes"][0]["flags"]


def test_hdd_only_and_read_only_do_not_warn():
    tracker = Tracker(NOW)
    hdd = replace(SSD, id="/hdd/904", media="hdd")
    at = feed(tracker, disks=(hdd,), speed=20 * MB)
    assert report(tracker, at)["level"] == "ok"
    tracker = Tracker(NOW)
    for seconds in range(0, 3601, 10):
        at = NOW + seconds
        reading = replace(SSD, read_rate=20 * MB, write_rate=0)
        tracker.add_disks(at, [reading], rate_delta(at - 10 if seconds else None, at, [reading]))
        tracker.add_processes(at, [replace(WRITER, read=seconds * 20 * MB)], True)
    result = report(tracker, at)
    assert result["level"] == "ok" and result["processes"][0]["read"] == 72 * GB


def test_ignored_and_collecting():
    tracker = Tracker(NOW)
    at = feed(tracker, duration=37 * 60)
    result = report(tracker, at)
    assert (result["state"], result["collectedMinutes"], result["disks"][0]["level"]) == ("collecting", 37, "collecting")
    assert result["processes"][0]["level"] == "ok"
    tracker = Tracker(NOW)
    at = feed(tracker)
    row = report(tracker, at, DiskIoSettings(ignore=("writer.exe",)))["processes"][0]
    assert row["write"] == 18 * GB and row["level"] == "ok" and "ignored" in row["flags"]


class Service:
    def __init__(self):
        self.readings = [SSD]
        self.listener = None

    def subscribe(self, listener):
        self.listener = listener

    def storage_readings(self):
        return self.readings

    def emit(self, at):
        self.listener({"time": at})


class ProcessIo:
    def __init__(self):
        self.readings = [WRITER]

    def sample(self):
        return self.readings

    def idle_seconds(self):
        return 301


def monitor(folder, *, start=NOW, settings=DiskIoSettings()):
    clock = [start]
    service, source, notices = Service(), ProcessIo(), []
    result = DiskIoMonitor(service, source, folder, lambda *notice: notices.append(notice),
                           lambda: settings, clock=lambda: clock[0])
    return result, service, source, clock, notices


def test_listener_skips_sleep_and_reports_unavailable(tmp_path):
    result, service, _, clock, _ = monitor(tmp_path)
    service.readings = [replace(SSD, write_rate=5 * MB)]
    for seconds in (0, 10, 130, 140):
        clock[0] = NOW + seconds
        service.emit(clock[0])
        result.sample()
    assert result.status("1h")["disks"][0]["windows"]["1h"]["write"] == 100 * MB
    service.readings = [replace(SSD, read_rate=None, write_rate=None)]
    clock[0] += 10
    service.emit(clock[0])
    result.sample()
    assert result.status("1h")["state"] == "unavailable"
    assert result.status("1h")["disks"][0]["writeRate"] is None


def test_stop_saves_the_last_disk_samples(tmp_path):
    result, service, source, clock, _ = monitor(tmp_path)
    sampled = threading.Event()
    old_sample = source.sample

    def sample():
        sampled.set()
        return old_sample()

    source.sample = sample
    result.start()
    try:
        assert sampled.wait(2)
        service.readings = [replace(SSD, write_rate=MB)]
        service.emit(clock[0])
        clock[0] += 10
        service.emit(clock[0])
    finally:
        result.stop()
    data = DiskIoStore(tmp_path).load(day_at(NOW))
    assert sum(hour[1] for hour in data["disks"][SSD.id]["hours"]) == 10 * MB


def test_disk_alert_lists_top_writers():
    # 一個程式一直慢慢寫（撐起 60 分鐘），另一個短時間寫很多（量大多是它），同名的兩個程序合計
    tracker = Tracker(NOW)
    steady = [ProcessReading(901, 1, "chat.exe", 0, 0), ProcessReading(902, 1, "chat.exe", 0, 0)]
    burst = ProcessReading(903, 1, "powershell.exe", 0, 0)
    system = ProcessReading(4, 1, "System", 0, 0)
    tracker.add_disks(NOW, [replace(SSD, write_rate=0)], [])
    tracker.add_processes(NOW, steady + [burst, system], True)
    for seconds in range(10, 3601, 10):
        stamp = NOW + seconds
        readings = [replace(SSD, write_rate=5 * MB)]
        tracker.add_disks(stamp, readings, rate_delta(stamp - 10, stamp, readings))
        big = 50 * MB * min(seconds, 480)                         # 前 8 分鐘每秒 50 MB
        tracker.add_processes(stamp, [replace(steady[0], write=seconds * MB), replace(steady[1], write=seconds * MB // 2),
                                      replace(burst, write=big), replace(system, write=seconds * 10 * MB)], True)
    names = {p.key: "powershell（bin\\backup.ps1）" for p in [burst]}
    disk = tracker.reports(NOW + 3600, DiskIoSettings(), names)[0]["1h"]["disks"][0]
    assert disk["level"] == "warn"
    assert [(w["name"], w["write"], w["activeMinutes"]) for w in disk["writers"]] == [
        ("powershell（bin\\backup.ps1）", 24 * GB, 8), ("chat", 5400 * MB, 60)]     # System 不列
    messages = tracker.alerts(NOW + 3600, DiskIoSettings(), [disk], [])
    assert "同一段時間寫最多的程式：powershell（bin\\backup.ps1） 24.0 GB（8 分鐘）、chat 5.4 GB（60 分鐘）。" in messages[0]
    saved = tracker.days[day_at(NOW)]["alerts"][0]["text"]
    assert "backup.ps1" not in saved and "powershell.exe 24.0 GB（8 分鐘）、chat.exe 5.4 GB" in saved   # 存檔不留腳本名稱


def test_disk_writers_only_with_alert_or_situation():
    # 短時間寫很多：不警示，但標成「短時間大量寫入」並列出是誰（SPEC D38）
    tracker = Tracker(NOW)
    at = feed(tracker, speed=100 * GB / 900, writing=900)
    disk = report(tracker, at)["disks"][0]
    assert disk["level"] == "ok" and [s["kind"] for s in disk["situations"]] == ["burst"]
    assert [w["name"] for w in disk["writers"]] == ["writer"]
    # 沒什麼在寫：不列
    tracker = Tracker(NOW)
    at = feed(tracker, speed=MB, writing=60)
    disk = report(tracker, at)["disks"][0]
    assert disk["situations"] == [] and disk["writers"] == []


def test_pid_reuse_counter_reset_and_grouping():
    tracker = Tracker(NOW)
    for step, created, written in ((0, 1, 75), (1, 1, 95), (2, 2, 1_000_000), (3, 2, 1), (4, 2, 71)):
        at = NOW + step * 10
        tracker.add_processes(at, [replace(WRITER, created=created, write=written)], False)
    recent = tracker.reports(at, DiskIoSettings())[1]
    assert sorted((p["key"], p["write"]) for p in recent) == [("900:1", 20), ("900:2", 70)]
    merged, = report(tracker, at)["processes"]                       # 畫面上同名的合成一列
    assert (merged["key"], merged["write"], merged["count"]) == ("900:2", 90, 2)
    for span in ("today", "7d"):
        row, = report(tracker, at, span=span)["processes"]
        assert (row["key"], row["write"]) == ("writer.exe", 90)


def test_local_midnight_saves_both_days_with_smart_bridge(tmp_path):
    midnight = datetime(2026, 12, 7).timestamp()
    result, service, source, clock, _ = monitor(tmp_path, start=midnight - 20)
    for seconds, smart in ((-20, 1000), (-10, 1001), (0, 1003), (10, 1004)):
        clock[0] = midnight + seconds
        service.readings = [replace(SSD, write_rate=MB, smart_write=smart)]
        source.readings = [replace(WRITER, write=(seconds + 20) * MB)]
        service.emit(clock[0])
        result.sample()
    today = day_at(midnight)
    saved = DiskIoStore(tmp_path).load(today - timedelta(days=1))
    assert saved["disks"][SSD.id]["hours"][23][1] == 20 * MB
    assert saved["processes"]["writer.exe"][1] == 20 * MB
    new = result.status("today")
    assert new["disks"][0]["windows"]["today"]["write"] == 3 * GB
    assert new["processes"][0]["write"] == 10 * MB
    assert result.tracker.days[today]["disks"][SSD.id]["smartWrite"] == [1003, 1004, 1001]


def test_notification_transition_restart_and_disabled(tmp_path):
    result, _, _, clock, notices = monitor(tmp_path)
    result.sample()
    clock[0] = feed(result.tracker)
    result.sample()
    assert len(notices) == 2
    assert any("同一段時間寫最多的程式" in msg for msg, _ in notices)
    assert all(title == "SSD 一直在寫入" for _, title in notices)
    result.sample()
    assert len(notices) == 2
    data = DiskIoStore(tmp_path).load(day_at(NOW))
    assert set(data["notified"]) == {f"disk:{SSD.id}", "process:writer.exe"}

    restarted, _, _, clock, notices = monitor(tmp_path, start=NOW + 3700)
    restarted.sample()
    clock[0] = feed(restarted.tracker, start=clock[0], speed=20 * MB)
    restarted.sample()
    assert notices == []
    assert len(restarted.status("1h")["alerts"]) == 4
    off, _, _, clock, notices = monitor(tmp_path / "off", settings=DiskIoSettings(notify=False))
    off.sample()
    clock[0] = feed(off.tracker)
    off.sample()
    assert notices == [] and len(off.status("1h")["alerts"]) == 2


def test_lifetime_priority_budget_prediction_and_smart_daily():
    drive = replace(SSD, smart_write=30_000, percent_used=5)
    days = [{"write": 40 * GB}, {"write": 60 * GB}]
    assert lifetime(drive, 700, days)["tbwSource"] == "user"
    estimated = lifetime(drive, None, days)
    assert estimated["tbwSource"] == "drive" and estimated["tbw"] == 600
    assert estimated["dailyBudgetGB"] == pytest.approx(600_000 / 1825)
    assert estimated["avg7dGB"] == 50 and estimated["yearsLeft"] == pytest.approx(570_000 / (365 * 50))
    assumed = lifetime(replace(drive, percent_used=4.9), None, days)
    assert (assumed["tbwSource"], assumed["tbw"]) == ("default", 300)
    tracker = Tracker(NOW)
    tracker.add_disks(NOW, [drive], [])
    newer = replace(drive, smart_write=30_010, write_rate=MB)
    tracker.add_disks(NOW + 10, [newer], rate_delta(NOW, NOW + 10, [newer]))
    row = report(tracker, NOW + 10)["disks"][0]
    assert row["windows"]["1h"]["write"] == 10 * MB
    assert row["daily"][0]["write"] == 10 * GB and row["daily"][0]["source"] == "smart"
    reset = replace(newer, smart_write=0)
    tracker.add_disks(NOW + 20, [reset], rate_delta(NOW + 10, NOW + 20, [reset]))
    daily = report(tracker, NOW + 20)["disks"][0]["daily"][0]
    assert (daily["write"], daily["source"]) == (20 * MB, "counted")


@pytest.mark.parametrize(("daily_gb", "level"), [(250, "ok"), (400, "warn"), (1000, "hot")])
def test_lifetime_warning(daily_gb, level):
    tracker = Tracker(NOW)
    at = feed(tracker, speed=0)
    day = tracker.days[day_at(at)]
    day["disks"][SSD.id]["smartWrite"] = [0, daily_gb, 0]
    assert report(tracker, at, DiskIoSettings(tbw={SSD.id: 500}))["disks"][0]["level"] == level


def test_store_replaces_atomically_and_prunes_only_date_files(tmp_path, monkeypatch, caplog):
    store = DiskIoStore(tmp_path)
    today = day_at(NOW)
    good = tmp_path / f"{today}.json"
    data = empty_day()
    data["processes"] = {f"fake{i}.exe": [1, i, 0, f"fake{i}.exe", i, False] for i in range(60)}
    store.save(today, data)
    saved = store.load(today)
    assert len(saved["processes"]) == 50 and saved["other"] == [10, 45]
    assert not list(tmp_path.glob("*.tmp"))

    def failed_replace(source, dest):
        assert dest == good and source.is_file() and dest.is_file()
        raise OSError("測試換檔失敗")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", failed_replace)
        with pytest.raises(OSError):
            store.save(today, empty_day())
    assert store.load(today) == saved and not list(tmp_path.glob("*.tmp"))
    old, keep = today - timedelta(days=90), today - timedelta(days=89)
    store.save(old, empty_day())
    store.save(keep, empty_day())
    bad = tmp_path / "2026-02-30.json"
    bad.write_text("{}", encoding="utf-8")
    unrelated = tmp_path / "notes.txt"
    unrelated.write_text("測試", encoding="utf-8")
    store.prune(today)
    assert store.load(old) is None and store.load(keep) is not None
    assert bad.exists() and unrelated.exists()
    good.write_text("{", encoding="utf-8")
    assert store.load(today) is None and "讀不到硬碟讀寫記錄" in caplog.text
    good.write_text('{"disks": {}}', encoding="utf-8")
    assert store.load(today) is None


def test_process_query_buffer_growth_and_x64_fields():
    source = WindowsProcessIo()
    source._buffer = ctypes.create_string_buffer(256)
    calls = []

    def query(kind, buffer, size, result_size):
        assert kind == 5
        length = ctypes.cast(result_size, ctypes.POINTER(ctypes.c_uint32))
        calls.append(size)
        length[0] = 600
        if size < length[0]:
            return 0xC0000004
        struct.pack_into("<I", buffer, 0, 300)
        struct.pack_into("<Q", buffer, 0x50, 800)
        struct.pack_into("<Q", buffer, 300 + 0x20, 100)
        struct.pack_into("<H", buffer, 300 + 0x38, 16)
        struct.pack_into("<Q", buffer, 300 + 0x40, ctypes.addressof(buffer) + 556)
        struct.pack_into("<QQ", buffer, 300 + 0x50, 901, 800)
        # 0xD0 起：Read／Write／OtherOperationCount（次數）＋Read／Write／OtherTransferCount（位元組），次數放不同的值抓偏移錯位
        struct.pack_into("<6Q", buffer, 300 + 0xD0, 7, 8, 9, 123, 456, 789)
        buffer[556:572] = "fake.exe".encode("utf-16-le")
        return 0

    source._query = query
    assert source.sample(only_pid=901) == [ProcessReading(901, 100, "fake.exe", 123, 456, 800)]
    assert len(calls) == 2 and calls[1] > 600


@pytest.mark.skipif(sys.platform != "win32" or ctypes.sizeof(ctypes.c_void_p) != 8,
                    reason="只有 64 位元 Windows 提供這組程式 I/O 欄位")
def test_windows_io_matches_own_counter(tmp_path):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    current = kernel.GetCurrentProcess
    current.argtypes = ()
    current.restype = ctypes.c_void_p
    counters = kernel.GetProcessIoCounters
    values_type = ctypes.c_uint64 * 6
    counters.argtypes = (ctypes.c_void_p, ctypes.POINTER(values_type))
    counters.restype = ctypes.c_int

    def own_write():
        values = values_type()
        assert counters(current(), ctypes.byref(values))
        return values[4]  # IO_COUNTERS.WriteTransferCount

    source = WindowsProcessIo()
    pid = os.getpid()
    before, = source.sample(only_pid=pid)
    old_write = own_write()
    size = 8 * 1024 * 1024
    with (tmp_path / "own-io.bin").open("wb") as handle:
        handle.write(bytes(size))
        handle.flush()
        os.fsync(handle.fileno())
    new_write = own_write()
    after, = source.sample(only_pid=pid)
    deadline = time.monotonic() + 0.5
    while after.write - before.write < size and time.monotonic() < deadline:
        time.sleep(0.05)
        after, = source.sample(only_pid=pid)
    delta, reference = after.write - before.write, new_write - old_write
    assert after.key == before.key and abs(delta - reference) <= 64 * 1024
    assert min(delta, reference) >= size, f"同一程序的取樣增量 {delta}，參考增量 {reference}"


def test_api_ranges_demo_and_put_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "frontend_dist", lambda: tmp_path / "missing")
    store = SettingsStore(tmp_path / "settings.json")
    drive_id = "/nvme/5"
    store.update(diskio={"tbw": {drive_id: 1200}})
    demo = DemoDiskIo(clock=lambda: NOW, settings=lambda: store.get().diskio)
    app = create_app(SensorService(NoneSource()), token="test-token", settings=store, diskio=demo)
    client = TestClient(app, base_url="http://127.0.0.1")
    one_hour, today, week = [client.get("/api/diskio", params={"range": span}).json() for span in ("1h", "today", "7d")]
    assert client.get("/api/diskio", params={"range": "bad"}).status_code == 422
    assert client.get("/api/diskio").json() == one_hour
    assert one_hour["state"] == "ok" and one_hour["collectedMinutes"] == 60 and one_hour["level"] == "hot"
    result = one_hour["disks"]
    sensor_service = SensorService(DemoSource())
    sensor_service.tick()
    readings = sensor_service.storage_readings()
    assert [(disk["id"], disk["name"]) for disk in result] == [(disk.id, disk.name) for disk in readings]
    for row, reading in zip(result, readings):
        assert row["readRate"] == reading.read_rate
        assert row["writeRate"] == reading.write_rate
        if row["ssd"]:
            assert row["life"]["writtenTB"] == pytest.approx(DRIVE_SMART[reading.id][2] / 1000)
            used = reading.percent_used if reading.percent_used is not None else 100 - reading.life_remaining
            assert row["life"]["percentUsed"] == used
    first = next(disk for disk in result if disk["id"] == drive_id)
    assert first["level"] == "warn" and first["windows"]["today"]["write"] > 0
    assert {disk["life"]["tbwSource"] for disk in result if disk["ssd"]} == {"user", "drive", "default"}
    assert all(len(disk["daily"]) == 30 for disk in result)
    assert next(disk for disk in result if not disk["ssd"])["level"] == "ok"
    driver = next(row for row in one_hour["processes"] if row["exe"] == "NVDisplay.Container.exe")
    assert driver["level"] == "hot" and {"known", "idle", "sustained"} <= set(driver["flags"])
    assert driver["known"]["date"] == "2026-11"
    assert today["processes"][0]["exe"] == "steam.exe" and today["processes"][0]["write"] == pytest.approx(40 * GB)
    assert week["processes"][0]["key"] == "steam.exe"
    body = client.get("/api/settings").json()
    body["diskio"] = {"notify": False, "tbw": {SSD.id: 900}, "ignore": [" STeaM.ExE "]}
    assert client.put("/api/settings", json=body).status_code == 403
    headers = {"X-HWGlance-Token": "test-token"}
    assert client.put("/api/settings", json=body, headers=headers).json()["diskio"]["ignore"] == ["steam.exe"]
    automatic = next(disk for disk in client.get("/api/diskio").json()["disks"] if disk["id"] == drive_id)
    assert automatic["life"]["tbwSource"] == "default"
    assert automatic["life"]["tbw"] == pytest.approx(readings[0].capacity * 0.3)
    body.pop("diskio")
    assert client.put("/api/settings", json=body, headers=headers).json()["diskio"]["notify"] is False
    body["diskio"] = {"procWarnGB": 20, "procHotGB": 10}
    assert client.put("/api/settings", json=body, headers=headers).status_code == 400


class NoneSource:
    kind = "demo"
    version = None

    def read(self):
        return self.tree

    def update(self, *, slow):
        pass


def test_storage_readings_use_latest_tree():
    source = NoneSource()
    service = SensorService(source, env={"admin": False, "pawnio": None})
    names = {"Read Rate": 420, "Write Rate": 0, "Data Read": 130, "Data Written": 140,
             "Percentage Used": 8, "Life": 92, "Total Space": 1000}
    source.tree = [RawHardware(SSD.id, SSD.name, "Storage", [
        RawSensor(str(i), name, "Data", value) for i, (name, value) in enumerate(names.items())
    ])]
    service.tick()
    assert service.storage_readings() == [DiskReading(SSD.id, SSD.name, "nvme", 420, 0, 130, 140, 8, 92, 1000)]
    source.tree = [source.tree[0].without_values()]
    service.tick()
    assert service.storage_readings() == [DiskReading(SSD.id, SSD.name, "nvme")]


def test_settings_limits_bad_values_and_save_only_changes():
    assert "diskio" not in to_json(parse({}))
    settings = parse({"diskio": {"diskWarnGB": 3, "diskHotGB": float("nan"), "procWarnGB": False,
                                  "tbw": {SSD.id: 1000, "bad": 9}, "ignore": ["A.exe", "a.exe", "x" * 261]}})
    assert settings.diskio == DiskIoSettings(diskWarnGB=3, tbw={SSD.id: 1000}, ignore=("a.exe",))
    assert to_json(settings)["diskio"] == {"diskWarnGB": 3, "tbw": {SSD.id: 1000}, "ignore": ["a.exe"]}
    assert diskio_from({"diskWarnGB": 30, "diskHotGB": 20}) == DiskIoSettings()
    assert diskio_from({"procWarnGB": 0.1, "procHotGB": 0.1}, strict=True).procHotGB == 0.1
    assert len(diskio_from({"ignore": [f"fake{i}.exe" for i in range(101)]}).ignore) == 100
    with pytest.raises(ValueError):
        diskio_from({"tbw": {SSD.id: 100001}}, strict=True)


def test_fake_monitor_cost(tmp_path, record_property):
    result, service, source, clock, _ = monitor(tmp_path)
    service.readings = [SSD]
    template = [ProcessReading(1000 + i, 1, f"fake{i}.exe", 0, 0) for i in range(400)]
    timings = []
    for step in range(362):
        clock[0] = NOW + step * 10
        source.readings = [replace(p, read=step * 1000, write=step * 1500) for p in template]
        for tick in range(1, 11):
            service.emit(clock[0] - 10 + tick)
        before = time.perf_counter()
        result.sample()
        timings.append((time.perf_counter() - before) * 1000)
    # 用另一輪的完整小時估計追蹤器遞增配置量；不計 Python 本體和 Windows 緩衝區。
    tracemalloc.start()
    try:
        tracker = Tracker(NOW)
        for step in range(361):
            tracker.add_processes(NOW + step * 10,
                                  (replace(p, read=step * 1000, write=step * 1500) for p in template), False)
        tracker.reports(NOW + 3600, DiskIoSettings())
        memory, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    metrics = (f"400 個假程式、1 顆硬碟：每輪中位數 {statistics.median(timings[30:]):.2f} ms，"
               f"95 百分位 {statistics.quantiles(timings[30:], n=20)[18]:.2f} ms，"
               f"追蹤資料 {memory / 1024**2:.2f} MiB，峰值 {peak / 1024**2:.2f} MiB")
    record_property("diskio_fake_cost", metrics)
    print(metrics)
    assert result.status("1h")["collectedMinutes"] == 60
