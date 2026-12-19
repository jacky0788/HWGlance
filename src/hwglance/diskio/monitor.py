"""背景取樣、存檔與通知。API 只拿已經算好的結果。"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from datetime import timedelta

from .store import DiskIoStore, compact
from .tracker import RANGES, Tracker, day_at, empty_status, rate_delta

log = logging.getLogger(__name__)
SAMPLE_INTERVAL = 10
SAVE_INTERVAL = 300
TITLE = "SSD 一直在寫入"


class DiskIoMonitor:
    def __init__(self, service, process_io, store, notify, settings, *, clock=time.time) -> None:
        self.service = service
        self.process_io = process_io
        self.store = DiskIoStore(store)
        self.notify = notify
        self.settings = settings
        self.clock = clock
        self.tracker = Tracker(clock())
        self._inbox = deque(maxlen=120)
        self._inbox_lock = threading.Lock()
        self._previous = None
        self._previous_disks = {}
        self._reports = {span: empty_status() for span in RANGES}
        self._last_day = None
        self._last_save = float("-inf")
        self._names = {}
        self._pending = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="diskio", daemon=True)
        service.subscribe(self._record)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.ident is not None:
            self._thread.join()

    def status(self, span: str) -> dict:
        return self._reports[span]

    def _record(self, snapshot: dict) -> None:
        now = snapshot["time"]
        readings = self.service.storage_readings()
        valid = [d for d in readings if self._previous_disks.get(d.id) == d.name]
        deltas = rate_delta(self._previous, now, valid)
        self._previous = now
        self._previous_disks = {d.id: d.name for d in readings
                                if d.read_rate is not None or d.write_rate is not None}
        with self._inbox_lock:
            self._inbox.append((now, readings, deltas))

    def _drain(self) -> None:
        with self._inbox_lock:
            batch = tuple(self._inbox)
            self._inbox.clear()
        for now, readings, deltas in batch:
            self.tracker.add_disks(now, readings, deltas)

    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                started = time.monotonic()
                self.sample()
                self._stop.wait(max(0, SAMPLE_INTERVAL - (time.monotonic() - started)))
        finally:
            self._drain()
            self._save(day_at(self.clock()))

    def sample(self) -> None:
        """做一輪。測試可餵假的時鐘、感測器和程式計數。"""
        now = self.clock()
        today = day_at(now)
        if self._last_day is None:
            for offset in range(30):
                day = today - timedelta(days=offset)
                if (data := self.store.load(day)) is not None:
                    self.tracker.days[day] = data
        rollover = self._last_day != today
        if rollover:
            self.store.prune(today)
            self._pending.clear()
            self._last_day = today
        try:
            readings = self.process_io.sample()
        except OSError as exc:
            if not self.tracker.process_failed:
                log.warning("硬碟讀寫監控取樣失敗：%s", exc)
            self.tracker.previous.clear()
            self.tracker.process_time = None
            self.tracker.process_failed = True
            readings = []
        else:
            try:
                idle = self.process_io.idle_seconds() > 300
            except OSError:
                idle = None
            self.tracker.process_source = getattr(self.process_io, "source", None) or "logical"
            self.tracker.add_processes(now, readings, idle)

        self._drain()
        # 感測執行緒可能在查程式期間送來比 now 新的讀數。
        now = max(now, self.tracker.disk_time or now)
        settings = self.settings()
        memory_load = None
        try:
            services = getattr(self.process_io, "services", None)
            if services is not None:
                self.tracker.services = {pid: tuple(name for name, _ in rows) for pid, rows in services().items()}
            load = getattr(self.process_io, "memory_load", None)
            memory_load = load() if load is not None else None
        except OSError as exc:
            log.debug("讀不到服務清單或記憶體用量：%s", exc)
        reports, recent = self.tracker.reports(now, settings, self._names, memory_load)
        display = getattr(self.process_io, "display_names", None)
        if display is not None:
            self._names = {key: name for key, name in self._names.items() if key in self.tracker.processes}
            shown = {(row["pid"], row["exe"].lower()) for view in reports.values() for row in view["processes"][:10]}
            keys = {p.key for p in readings if (p.pid, p.exe.lower()) in shown and p.key not in self._names}
            if keys:
                self._names.update(display(readings, keys))
                reports, recent = self.tracker.reports(now, settings, self._names, memory_load)

        self._pending.extend(self.tracker.alerts(now, settings, reports["1h"]["disks"], recent,
                                                 reports["1h"]["patterns"]))
        if not settings.notify:
            self._pending.clear()
        alerts = list(self.tracker.days.get(day_at(now), {}).get("alerts", []))
        for view in reports.values():
            view["alerts"] = alerts
        self._reports = reports
        if self._pending or rollover or now - self._last_save >= SAVE_INTERVAL:
            if self._save(day_at(now)):
                self._last_save = now
                for message in self._pending:
                    try:
                        self.notify(message, TITLE)
                    except Exception:
                        log.warning("無法顯示硬碟讀寫通知。")
                self._pending.clear()

    def _save(self, today) -> bool:
        for day in sorted(self.tracker.dirty):
            try:
                data = self.tracker.days[day]
                self.store.save(day, data)
            except OSError as exc:
                log.warning("無法儲存硬碟讀寫記錄 %s：%s", day, exc)
                continue
            self.tracker.dirty.remove(day)
            if day < today:
                self.tracker.days[day] = compact(data)
        return not self.tracker.dirty
