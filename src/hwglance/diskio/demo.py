"""用假計數跑同一套監控邏輯。沒有磁碟或 Windows 呼叫。"""
from __future__ import annotations

import time
from dataclasses import replace
from datetime import timedelta

from ..sensors.demo import DRIVES, DRIVE_IO_RATES, DRIVE_SMART, NVME_HEALTH
from ..settings import DiskIoSettings
from .tracker import GB, MB, DiskReading, ProcessReading, Tracker, day_at, empty_day, rate_delta

NVME = "/nvme/5"
DOWNLOAD_DISK = "/nvme/4"


class DemoDiskIo:
    def __init__(self, *, clock=time.time, settings=DiskIoSettings) -> None:
        self.clock = clock
        self.settings = settings
        self._updated = None
        self._settings = None
        self._reports = {}

    def status(self, span: str) -> dict:
        now = self.clock()
        settings = self.settings()
        if self._updated is None or abs(now - self._updated) >= 10 or settings != self._settings:
            self._reports = self._make(now, settings)
            self._updated = now
            self._settings = settings
        return self._reports[span]

    @staticmethod
    def _sample(at: int, end: int) -> tuple:
        steady = at > end - 3600
        download = 40 * GB / 900 if end - 7200 < at <= end - 6300 else 0
        chrome = 180_000 if at // 60 % 5 == 0 else 15_000
        programs = [(10_000, 5 * MB if steady else 0), (130_000, download), (250_000, chrome),
                    (200_000, 115_000), (850_000, 0), (3000, 2000)]
        disks = dict(DRIVE_IO_RATES)
        read, write = disks[NVME]
        disks[NVME] = read, write if steady else write - 5 * MB
        read, write = disks[DOWNLOAD_DISK]
        disks[DOWNLOAD_DISK] = read, write + download
        return at, steady, programs, disks

    @staticmethod
    def _make(now: float, settings: DiskIoSettings) -> dict:
        end = int(now // 60) * 60
        start = end - 3 * 3600
        today = day_at(end)
        tracker = Tracker(start)
        programs = [
            (112, "NVDisplay.Container.exe"), (113, "steam.exe"), (114, "chrome.exe"),
            (4, "System"), (115, "MsMpEng.exe"), (116, "HWGlance.exe"),
        ]
        samples = [DemoDiskIo._sample(at, end) for at in range(start, end + 1, 10)]
        drives = []
        for hid, name, _, _, _, capacity in DRIVES:
            life, read, written, _, _ = DRIVE_SMART[hid]
            used = NVME_HEALTH[hid][2] if hid in NVME_HEALTH else None
            drives.append(DiskReading(hid, name, hid.split("/")[1], smart_read=read, smart_write=written,
                                      percent_used=used, life_remaining=life, capacity=capacity))
        # 從即時監控顯示的 SMART 總量往回推，再逐筆加回最近三小時的讀寫量。
        totals = {
            disk.id: [sum(rates[disk.id][i] * 10 for _, _, _, rates in samples[1:]) for i in (0, 1)]
            for disk in drives
        }
        remaining = {hid: amounts.copy() for hid, amounts in totals.items()}
        counts = [[0, 0] for _ in programs]
        for offset in range(1, 30):
            day = empty_day()
            for i, disk in enumerate(drives):
                amount = (2 + (offset + i) % 6 * 2) * GB
                if disk.id == NVME:
                    amount *= 2
                hours = [[0, 0] for _ in range(24)]
                hours[12] = [amount * 2, amount]
                row = {"name": disk.name, "hours": hours, "active": 0}
                for index, (field, total, multiplier) in enumerate((("smartRead", disk.smart_read, 2),
                                                                    ("smartWrite", disk.smart_write, 1))):
                    if total is not None:
                        daily = multiplier * amount / GB
                        prior = sum(2 + (past + i) % 6 * 2 for past in range(1, offset))
                        previous_gb = prior * (2 if disk.id == NVME else 1) * multiplier
                        latest = total - totals[disk.id][index] / GB - previous_gb
                        row[field] = [latest - daily, latest, latest - daily]
                day["disks"][disk.id] = row
            day["processes"]["chrome.exe"] = [GB, GB, 1 << 720, "chrome.exe", 114, False]
            tracker.days[today - timedelta(days=offset)] = day

        previous = None
        for at, steady, program_rates, disk_rates in samples:
            for count, (read, write) in zip(counts, program_rates):
                count[0] += round(read * 10)
                count[1] += round(write * 10)
            tracker.add_processes(at, (ProcessReading(pid, 1, exe, *count)
                                       for (pid, exe), count in zip(programs, counts)), steady)
            readings = []
            for disk in drives:
                read, write = disk_rates[disk.id]
                pending = remaining[disk.id]
                if previous is not None:
                    pending[0] -= read * 10
                    pending[1] -= write * 10
                readings.append(replace(disk, read_rate=read, write_rate=write,
                                        smart_read=None if disk.smart_read is None else disk.smart_read - pending[0] / GB,
                                        smart_write=None if disk.smart_write is None else disk.smart_write - pending[1] / GB))
            tracker.add_disks(at, readings, rate_delta(previous, at, readings))
            tracker.trim(at)
            previous = at
        reports, processes = tracker.reports(end, settings)
        tracker.alerts(end, settings, reports["1h"]["disks"], processes)
        alerts = list(tracker.days.get(today, {}).get("alerts", []))
        for view in reports.values():
            view["alerts"] = alerts
            view["updated"] = now
        return reports
