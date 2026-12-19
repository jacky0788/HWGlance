"""程式的量只算真的寫進硬碟的（SPEC D39）。真的計數只讀測試自己的程序、只寫 pytest 的暫存資料夾。"""
from __future__ import annotations

import ctypes
import os
import struct
import sys
import threading
from dataclasses import replace
from datetime import datetime

import pytest

from hwglance.diskio.tracker import MB, DiskReading, ProcessReading, Tracker, rate_delta
from hwglance.diskio.windows import WindowsProcessIo
from hwglance.settings import DiskIoSettings

NOW = datetime(2026, 12, 19, 12).timestamp()
SSD = DiskReading("/nvme/990", "測試 NVMe", "nvme", 0, 0, capacity=1000)
HDD = DiskReading("/hdd/991", "測試 HDD", "hdd", 0, 0, capacity=4000)


def fake_source(extended: bool) -> WindowsProcessIo:
    """一個程式、2 條執行緒；extended 時執行緒後面接硬碟計數，再接名稱。"""
    source = WindowsProcessIo()
    source._buffer = ctypes.create_string_buffer(4096)

    def query(_kind, buffer, _size, result_size):
        extra = 0x100 + 2 * 0x50
        name = extra + (0x170 if extended else 0)
        struct.pack_into("<II", buffer, 0, 0, 2)
        struct.pack_into("<H", buffer, 0x38, 16)
        struct.pack_into("<Q", buffer, 0x40, ctypes.addressof(buffer) + name)
        struct.pack_into("<QQ", buffer, 0x50, 901, 800)
        struct.pack_into("<6Q", buffer, 0xD0, 1, 2, 3, 111, 222, 333)
        if extended:
            struct.pack_into("<5Q", buffer, extra, 44, 55, 6, 7, 8)
        buffer[name:name + 16] = "fake.exe".encode("utf-16-le")
        ctypes.cast(result_size, ctypes.POINTER(ctypes.c_uint32))[0] = name + 16
        return 0

    source._query = query
    return source


@pytest.mark.parametrize(("extended", "kind", "amounts"), [(True, "disk", (44, 55)), (False, "logical", (111, 222))])
def test_uses_disk_counters_or_falls_back(extended, kind, amounts):
    source = fake_source(extended)
    assert source.sample() == [ProcessReading(901, 0, "fake.exe", *amounts, 800)]
    assert source.source == kind


@pytest.mark.skipif(sys.platform != "win32" or ctypes.sizeof(ctypes.c_void_p) != 8, reason="只有 64 位元 Windows")
def test_own_pipe_writes_are_not_disk_writes(tmp_path):
    source, pid, size = WindowsProcessIo(), os.getpid(), 8 * 1024 * 1024
    first, = source.sample(only_pid=pid)
    if source.source != "disk":
        pytest.skip("這版 Windows 沒有每個程式的硬碟計數")
    reader, writer = os.pipe()

    def drain():
        while os.read(reader, 65536):
            pass

    thread = threading.Thread(target=drain)
    thread.start()
    try:
        for _ in range(size // 4096):
            os.write(writer, bytes(4096))
    finally:
        os.close(writer)
        thread.join()
        os.close(reader)
    piped, = source.sample(only_pid=pid)
    assert piped.write - first.write < MB
    with (tmp_path / "own.bin").open("wb") as handle:
        handle.write(os.urandom(size))
        handle.flush()
        os.fsync(handle.fileno())
    written, = source.sample(only_pid=pid)
    assert written.write - piped.write >= size


def run(ssd_rate, hdd_rate, process_rate, *, last_ssd_rate=0):
    tracker, process = Tracker(NOW), ProcessReading(995, 1, "app.exe", 0, 0)
    tracker.add_disks(NOW, [SSD, HDD], [])
    tracker.add_processes(NOW, [process], False)
    for seconds in range(10, 3601, 10):
        at = NOW + seconds
        disks = [replace(SSD, write_rate=ssd_rate), replace(HDD, write_rate=hdd_rate)]
        if last_ssd_rate is None and seconds == 3600:
            disks[0] = replace(SSD, write_rate=None)
            disks.append(replace(SSD, id="/nvme/992"))
        tracker.add_disks(at, disks, rate_delta(at - 10, at, disks))
        tracker.add_processes(at, [replace(process, write=round(process_rate * seconds))], False)
    return tracker.reports(NOW + 3600, DiskIoSettings())[0]["1h"]["processes"][0]


def test_process_warning_needs_ssd_writes():
    to_hdd = run(0.1 * MB, 5 * MB, 5 * MB)
    assert to_hdd["level"] == "ok" and "SSD 實際沒有寫這麼多" in "".join(to_hdd["reasons"])
    to_ssd = run(5 * MB, 0, 5 * MB)
    assert to_ssd["level"] == "hot" and "SSD 實際沒有" not in "".join(to_ssd["reasons"])
    partly = run(1 * MB, 4 * MB, 5 * MB)          # SSD 一小時 3.6 GB：降成注意，不是警告
    assert partly["level"] == "warn"


def test_incomplete_ssd_data_does_not_hide_warning():
    assert run(0.1 * MB, 5 * MB, 5 * MB, last_ssd_rate=None)["level"] == "hot"
