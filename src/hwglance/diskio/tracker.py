"""硬碟和程式 I/O 的累計與判斷。時間和讀數由呼叫方提供。"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from math import ceil

from ..settings import DiskIoSettings
from ..system import describe_process
from .known import KNOWN
from .situations import TITLES, classify_hour, find_bursts, kind_of, periodic, steady

GB = 10**9
MB = 10**6
MAX_GAP = 30
RANGES = ("1h", "today", "7d")
LEVEL = {"ok": 0, "collecting": 0, "warn": 1, "hot": 2}
SYSTEM_EXES = {"system", "registry", "memory compression"}
ProcessKey = tuple[int, int]


@dataclass(frozen=True, slots=True)
class DiskReading:
    id: str
    name: str
    media: str
    read_rate: float | None = None
    write_rate: float | None = None
    smart_read: float | None = None       # GB
    smart_write: float | None = None
    percent_used: float | None = None
    life_remaining: float | None = None
    capacity: float | None = None        # GB


@dataclass(frozen=True, slots=True)
class ProcessReading:
    pid: int
    created: int
    exe: str
    read: int
    write: int
    parent: int = 0

    @property
    def key(self) -> ProcessKey:
        return self.pid, self.created

    @property
    def group(self) -> str:
        return self.exe.lower() or f"{self.pid}:{self.created}"

    @property
    def system(self) -> bool:
        return self.pid == 4 or self.exe.lower().removesuffix(".exe") in SYSTEM_EXES


def day_at(timestamp: float) -> date:
    return datetime.fromtimestamp(timestamp).date()


def empty_day() -> dict:
    # bursts：[執行檔小寫, 執行檔, 開始分鐘, 結束分鐘, 位元組]，判斷「定期大量寫入」用（SPEC D38）
    return {"disks": {}, "processes": {}, "other": [0, 0], "alerts": [], "notified": [], "bursts": []}


def minutes(start: float, end: float) -> Iterator[tuple[int, float]]:
    """把 [start, end) 切開，讓跨分鐘、跨日的量都進正確的格。"""
    while start < end:
        minute = int(start // 60)
        boundary = min(end, (minute + 1) * 60)
        yield minute, boundary - start
        start = boundary


def rate_delta(previous: float | None, now: float, readings: list[DiskReading]) -> list:
    """感測回呼只把 B/s 換成各分鐘的位元組，跨太久就不計。"""
    if previous is None or not 0 < now - previous <= MAX_GAP:
        return []
    return [(minute, [(d.id, (d.read_rate or 0) * span, (d.write_rate or 0) * span)
                      for d in readings if d.read_rate is not None or d.write_rate is not None])
            for minute, span in minutes(previous, now)]


def totals(read: float = 0, write: float = 0, active: int = 0) -> dict:
    return {"read": round(read), "write": round(write), "activeMinutes": active}


def daily_disk(day: date, row: dict) -> dict:
    amounts = [sum(hour[i] for hour in row["hours"]) for i in (0, 1)]
    source = "counted"
    for i, field in enumerate(("smartRead", "smartWrite")):
        sample = row.get(field)
        if sample is not None and sample[2] is not None and sample[1] >= sample[2]:
            amounts[i] = (sample[1] - sample[2]) * GB
            if i == 1:
                source = "smart"
    return {"date": day.isoformat(), "read": round(amounts[0]), "write": round(amounts[1]),
            "source": source}


def lifetime(disk: DiskReading, tbw: float | None, days: list[dict]) -> dict:
    used = disk.percent_used
    if used is None and disk.life_remaining is not None:
        used = 100 - disk.life_remaining
    written = None if disk.smart_write is None else disk.smart_write / 1000
    source = None
    if tbw is not None:
        source = "user"
    elif used is not None and used >= 5 and written:
        tbw, source = written / (used / 100), "drive"
    elif disk.capacity:
        tbw, source = disk.capacity / 1000 * 300, "default"
    budget = None if tbw is None else tbw * 1000 / (5 * 365)
    avg = sum(day["write"] for day in days) / (len(days) * GB) if days else None
    years = None
    if tbw is not None and written is not None and avg:
        years = max(0, tbw - written) * 1000 / (365 * avg)
    return {"percentUsed": used, "writtenTB": written, "tbw": tbw, "tbwSource": source,
            "dailyBudgetGB": budget, "avg7dGB": avg, "yearsLeft": years}


def empty_status() -> dict:
    return {"state": "unavailable", "collectedMinutes": 0, "updated": None, "level": "ok",
            "notes": ["還沒有硬碟讀寫速度資料。"], "disks": [], "processes": [], "flagged": [], "patterns": [],
            "alerts": [], "processSource": "logical"}


class Tracker:
    def __init__(self, started: float, days: dict[date, dict] | None = None) -> None:
        self.started = started
        self.days = days if days is not None else {}
        self.dirty: set[date] = set()
        self.disks: list[DiskReading] = []
        self.disk_time: float | None = None
        self.previous: dict[ProcessKey, ProcessReading] = {}
        self.process_time: float | None = None
        self.process_failed = False
        self.process_source = "logical"      # disk：真的寫進硬碟的量；logical：含管線、快取（SPEC D39）
        self.processes: dict[ProcessKey, ProcessReading] = {}
        self.disk_minutes: dict[str, int] = {}
        self.disk_buckets: dict[int, dict[str, list[float]]] = defaultdict(dict)
        self.proc_buckets: dict[int, dict[ProcessKey, list[int]]] = defaultdict(dict)
        self.idle: dict[int, list[float]] = {}
        self.levels: dict[tuple[str, str], str] = {}
        self.services: dict[int, tuple[str, ...]] = {}     # svchost 的 pid → 服務短名（monitor 每分鐘更新）

    def _day(self, day: date) -> dict:
        self.dirty.add(day)
        return self.days.setdefault(day, empty_day())

    def add_disks(self, now: float, readings: list[DiskReading], deltas: list) -> None:
        previous_ids = {disk.id: disk.name for disk in self.disks}
        for disk in readings:
            if previous_ids.get(disk.id) != disk.name:
                self.disk_minutes.pop(disk.id, None)
                for bucket in self.disk_buckets.values():
                    bucket.pop(disk.id, None)
            if disk.write_rate is None:
                self.disk_minutes.pop(disk.id, None)
            else:
                self.disk_minutes.setdefault(disk.id, ceil(now / 60) - 1)
        self.disks, self.disk_time = readings, now
        by_id = {disk.id: disk for disk in readings}
        self.disk_minutes = {key: minute for key, minute in self.disk_minutes.items() if key in by_id}
        today = day_at(now)
        for disk in readings:
            if any(value is not None for value in (disk.read_rate, disk.write_rate, disk.smart_read, disk.smart_write)):
                row = self._disk_day(today, disk)
                for field, value in (("smartRead", disk.smart_read), ("smartWrite", disk.smart_write)):
                    if value is not None:
                        self._smart(today, disk, row, field, value)
        for minute, changes in deltas:
            when = datetime.fromtimestamp(minute * 60)
            for disk_id, read, write in changes:
                row = self._disk_day(when.date(), by_id[disk_id])
                slot = row["hours"][when.hour]
                bucket = self.disk_buckets[minute].setdefault(disk_id, [0.0, 0.0])
                slot[0] += read
                slot[1] += write
                bucket[0] += read
                bucket[1] += write
                if bucket[1] >= 10 * MB:
                    row["active"] |= 1 << (when.hour * 60 + when.minute)

    def _disk_day(self, day: date, disk: DiskReading) -> dict:
        disks = self._day(day)["disks"]
        if disk.id not in disks or disks[disk.id]["name"] != disk.name:
            disks[disk.id] = {"name": disk.name, "hours": [[0.0, 0.0] for _ in range(24)], "active": 0}
        return disks[disk.id]

    def _smart(self, day: date, disk: DiskReading, row: dict, field: str, value: float) -> None:
        if field not in row:
            previous = self.days.get(day - timedelta(days=1), {}).get("disks", {}).get(disk.id, {})
            pair = previous.get(field) if previous.get("name") == disk.name else None
            # 跨午夜的差額歸到今天。計數重設時，從今天第一筆重新累計。
            first = pair[1] if pair and 0 <= pair[1] <= value else value
            row[field] = [value, value, first]
        elif value < row[field][1]:
            # 當天的 SMART 有缺口，這天改用速率累計。
            row[field][1:] = [value, None]
        else:
            row[field][1] = value

    def add_processes(self, now: float, readings: Iterable[ProcessReading], idle: bool | None) -> None:
        current = {p.key: p for p in readings}
        if self.process_time is not None and 0 < now - self.process_time <= MAX_GAP:
            span = now - self.process_time
            parts = list(minutes(self.process_time, now))
            changes = []
            for key, p in current.items():
                old = self.previous.get(key)
                if old is not None and p.read >= old.read and p.write >= old.write:
                    read, write = p.read - old.read, p.write - old.write
                    if read or write:
                        changes.append((p, read, write))
            elapsed = 0.0
            for index, (minute, duration) in enumerate(parts):
                if idle is not None:
                    count = self.idle.setdefault(minute, [0.0, 0.0])
                    count[0] += duration if idle else 0
                    count[1] += duration
                when = datetime.fromtimestamp(minute * 60)
                day = when.date()
                bit = 1 << (when.hour * 60 + when.minute)
                before = elapsed / span
                elapsed += duration
                last = index == len(parts) - 1
                after = elapsed / span
                for p, read, write in changes:
                    # 整數分配，最後一格保留餘數。
                    end_read, end_write = (read, write) if last else (int(read * after), int(write * after))
                    r, w = end_read - int(read * before), end_write - int(write * before)
                    self._process_delta(day, minute, bit, p, r, w)
        self.process_time, self.previous = now, current
        self.process_failed = False

    def _process_delta(self, day: date, minute: int, bit: int, p: ProcessReading, read: int, write: int) -> None:
        self.processes[p.key] = p
        amount = self.proc_buckets[minute].setdefault(p.key, [0, 0])
        prior_write = amount[1]
        amount[0] += read
        amount[1] += write
        row = self._day(day)["processes"].setdefault(p.group, [0, 0, 0, p.exe, p.pid, p.system])
        row[0] += read
        row[1] += write
        if prior_write < 5 * MB <= amount[1]:
            row[2] |= bit
        row[4] = p.pid
        row[5] = row[5] or p.system

    def trim(self, now: float) -> None:
        first = ceil(now / 60) - 60
        for mapping in (self.disk_buckets, self.proc_buckets, self.idle):
            for minute in tuple(mapping):
                if minute < first:
                    del mapping[minute]
        keys = {key for bucket in self.proc_buckets.values() for key in bucket}
        self.processes = {key: p for key, p in self.processes.items() if key in keys}
        today = day_at(now)
        for day in tuple(self.days):
            if day < today - timedelta(days=29) and day not in self.dirty:
                del self.days[day]

    def reports(self, now: float, settings: DiskIoSettings,
                names: dict[ProcessKey, str] | None = None,
                memory_load: float | None = None) -> tuple[dict, list[dict]]:
        self.trim(now)
        names = names or {}
        today = day_at(now)
        first = ceil(now / 60) - 60
        collected = max(0, min(60, int((now - self.started) // 60)))
        idle_minutes = {minute for minute, (idle, seen) in self.idle.items() if idle * 2 >= seen}
        available = (self.disk_time is not None and 0 <= now - self.disk_time <= MAX_GAP
                     and any(d.read_rate is not None or d.write_rate is not None for d in self.disks))
        state = ("ok" if collected == 60 else "collecting") if available else "unavailable"
        notes = []
        if not available:
            notes.append("讀不到硬碟讀寫速度。請確認 HWGlance 以系統管理員身分執行，或等硬碟讀取恢復。")
        elif any(d.read_rate is None or d.write_rate is None for d in self.disks):
            notes.append("有些硬碟暫時缺少讀取或寫入速度。")
        if self.process_failed:
            notes.append("暫時讀不到程式的讀寫計數。")
        any_ssd = available and any(d.media in ("ssd", "nvme") and d.write_rate is not None for d in self.disks)
        recent = self._recent_processes(settings, names, idle_minutes, any_ssd and collected == 60,
                                        self._ssd_steady())
        candidates = merge_writers(recent, self.services)
        disks = [self._disk_report(d, first, today, settings, collected, idle_minutes, available,
                                   candidates, memory_load)
                 for d in self.disks]
        writers = top_writers(recent)
        for disk in disks:
            disk["writers"] = writers if LEVEL[disk["level"]] or disk["situations"] else []
        self._record_bursts(today, first, ceil(now / 60) - 1)
        patterns = self._patterns(today, settings, names, recent)
        top_level = max((row["level"] for row in disks + recent + patterns), key=LEVEL.get, default="ok")
        merged = merge_rows(recent)
        common = {"state": state, "collectedMinutes": collected, "updated": now, "notes": notes,
                  "level": top_level if LEVEL[top_level] else "ok", "disks": disks, "patterns": patterns,
                  # 要注意的程式：每個時間範圍都一樣，切到 7 天也不會因為排在後面就看不到
                  "flagged": sorted((row for row in merged if LEVEL[row["level"]]),
                                    key=lambda row: (-LEVEL[row["level"]], *rank(row))),
                  "alerts": list(self.days.get(today, {}).get("alerts", [])), "processSource": self.process_source}
        grouped = {p.group: row for p, row in self._strongest(recent)}
        rows = {"1h": merged, "today": self._daily_processes(today, 1, grouped, settings),
                "7d": self._daily_processes(today, 7, grouped, settings)}
        return {span: {**common, "processes": sorted(rows[span], key=rank)[:30]} for span in RANGES}, recent

    def _disk_report(self, disk, first, today, settings, collected, idle_minutes, available,
                     candidates=(), memory_load=None) -> dict:
        buckets = [(minute, bucket[disk.id]) for minute, bucket in self.disk_buckets.items() if disk.id in bucket]
        active = {minute for minute, (_, write) in buckets if write >= 10 * MB}
        read, write = (sum(values[i] for _, values in buckets) for i in (0, 1))
        daily = []
        for offset in range(30):
            day = today - timedelta(days=offset)
            row = self.days.get(day, {}).get("disks", {}).get(disk.id)
            if row is not None and row["name"] == disk.name:
                daily.append(daily_disk(day, row))
        week = [row for row in daily if row["date"] >= (today - timedelta(days=6)).isoformat()]
        current = next((row for row in week if row["date"] == today.isoformat()), {})
        ssd = disk.media in ("ssd", "nvme")
        life = lifetime(disk, settings.tbw.get(disk.id), week) if ssd else lifetime(DiskReading("", "", ""), None, [])
        recent_active = []
        for offset in range(7):
            row = self.days.get(today - timedelta(days=offset), {}).get("disks", {}).get(disk.id, {})
            recent_active.append(row["active"].bit_count() if row.get("name") == disk.name else 0)
        windows = {"1h": totals(read, write, len(active)),
                   "today": totals(current.get("read", 0), current.get("write", 0), recent_active[0]),
                   "7d": totals(sum(row["read"] for row in week), sum(row["write"] for row in week), sum(recent_active))}
        level, reasons, situations = "ok", [], []

        def situation(kind: str, kind_level: str) -> None:
            nonlocal level
            situations.append({"kind": kind, "title": TITLES[kind], "level": kind_level})
            if LEVEL[kind_level] > LEVEL[level]:
                level = kind_level

        if ssd and available and disk.write_rate is not None:
            if collected < 60 or self.disk_minutes.get(disk.id, first) > first:
                level = "collecting"
                reasons.append("正在收集最近 1 小時的寫入資料。")
            else:
                found = classify_hour([values[1] for _, values in buckets], list(candidates),
                                      settings.diskWarnGB, settings.diskHotGB, memory_load)
                if found is not None:
                    situation(found["kind"], found["level"])
                    reasons.append(hour_text(found, write, len(active), len(active & idle_minutes), memory_load))
            avg, budget = life["avg7dGB"], life["dailyBudgetGB"]
            today_write = current.get("write", 0) / GB
            if budget and today_write > budget:
                situation("today", "warn")
                reasons.append(f"今天已經寫了 {today_write:.1f} GB，超過每天額度 {budget:.1f} GB。")
            if avg is not None and budget and avg > budget:
                situation("wear", "hot" if avg > 3 * budget else "warn")
                reasons.append(f"近 7 天平均每天寫入 {avg:.1f} GB，超過每天額度 {budget:.1f} GB。")
        if not reasons:
            if not ssd:
                reasons.append("機械硬碟只統計讀寫量。" if disk.media == "hdd" else "這顆硬碟的媒體種類不明。")
            elif not available or disk.write_rate is None:
                reasons.append("暫時讀不到這顆 SSD 的寫入速度。")
            else:
                reasons.append("目前沒有持續大量寫入的警示。")
        return {"id": disk.id, "name": disk.name, "media": disk.media, "ssd": ssd,
                "readRate": disk.read_rate if available else None, "writeRate": disk.write_rate if available else None,
                "windows": windows, "daily": list(reversed(daily)), "life": life, "level": level, "reasons": reasons,
                "situations": situations}

    def _ssd_steady(self) -> float | None:
        """全部 SSD 合計的持續寫入量；有 SSD 暫時讀不到時是 None（不拿不完整的量否定程式的警示）。"""
        ssds = [disk for disk in self.disks if disk.media in ("ssd", "nvme")]
        if any(disk.write_rate is None for disk in ssds):
            return None
        return steady([sum(bucket[disk.id][1] for disk in ssds if disk.id in bucket)
                       for bucket in self.disk_buckets.values()])

    def _recent_processes(self, settings, names, idle_minutes, ready, ssd_steady=None) -> list[dict]:
        accumulated = {}
        per_minute: dict[ProcessKey, list[int]] = defaultdict(list)
        for minute, bucket in self.proc_buckets.items():
            for key, (read, write) in bucket.items():
                amount = accumulated.setdefault(key, [0, 0, 0, 0])
                amount[0] += read
                amount[1] += write
                per_minute[key].append(write)
                if write >= 5 * MB:
                    amount[2] += 1
                    amount[3] += minute in idle_minutes
        out = []
        for key, (read, write, active, idle) in accumulated.items():
            held = steady(per_minute[key])
            p = self.processes[key]
            flags = []
            idle_share = idle / active if active else 0
            name = names.get(key) or describe_process(p.exe, None, p.pid)
            if p.group in KNOWN:
                flags.append("known")
            if p.system:
                flags.append("system")
            if p.group in settings.ignore:
                flags.append("ignored")
            level, elsewhere = "ok", False
            if ready and active >= 45:
                flags.append("sustained")
                if idle_share >= 0.5:
                    flags.append("idle")
                if not p.system and "ignored" not in flags:
                    # 只看持續寫入量（每分鐘中位數 × 60），前面幾分鐘的爆量不算進來（SPEC D38）
                    level = hourly_level(held, active, settings.procWarnGB, settings.procHotGB)
                    if level != "ok" and ssd_steady is not None:
                        # 一個程式寫進 SSD 的量不會超過所有 SSD 實際寫入的量，多的是寫到機械硬碟或沒進硬碟
                        level = hourly_level(min(held, ssd_steady), active, settings.procWarnGB, settings.procHotGB)
                        elsewhere = level == "ok"
            category = None if p.system else kind_of(p.exe, self.services.get(p.pid, ()))
            reasons = []
            idle_text = "（電腦閒置時也在寫）" if "idle" in flags else ""   # 跟硬碟的說明同一種寫法
            if "sustained" in flags:
                reasons.append(f"最近 1 小時寫了 {write / GB:.1f} GB（持續寫入約 {held / GB:.1f} GB），"
                               f"60 分鐘裡有 {active} 分鐘在寫{idle_text}。")
                if elsewhere:
                    reasons.append("同一段時間 SSD 實際沒有寫這麼多，不列入警示。")
            elif category and write >= GB:
                reasons.append(f"最近 1 小時短時間寫了 {write / GB:.1f} GB，{CATEGORY_TEXT[category]}會這樣。")
            elif idle_text:
                reasons.append("電腦閒置時也在寫。")
            if p.system:
                reasons = ["Windows 的快取與對應檔寫回會記在系統程式名下，看不出原本是哪個程式在寫。"]
            out.append({"key": f"{p.pid}:{p.created}", "name": name, "exe": p.exe, "pid": p.pid,
                        **totals(read, write, active), "steady": round(held), "category": category,
                        "idleShare": idle_share, "level": level, "flags": flags,
                        "known": KNOWN.get(p.group), "reasons": reasons})
        return out

    def _record_bursts(self, today: date, first: int, current: int) -> None:
        """最近 60 分鐘裡已經結束的爆量記進當天（同一段只記一次），給「定期大量寫入」用。"""
        by_key: dict[ProcessKey, dict[int, float]] = defaultdict(dict)
        for minute, bucket in self.proc_buckets.items():
            for key, (_, write) in bucket.items():
                by_key[key][minute] = write
        day = None
        for key, writes in by_key.items():
            p = self.processes.get(key)
            if p is None or p.system:
                continue
            for start, end, amount in find_bursts(writes, first, current):
                if day_at(start * 60) != today:
                    continue
                day = day or self._day(today)
                if not any(row[0] == p.group and row[2] == start for row in day["bursts"]):
                    day["bursts"].append([p.group, p.exe, start, end, round(amount)])

    def _patterns(self, today: date, settings: DiskIoSettings, names: dict, recent: list[dict]) -> list[dict]:
        """今天同一個程式爆量好幾次、間隔差不多（排程的備份、同步）。"""
        by_group: dict[str, list] = defaultdict(list)
        for row in self.days.get(today, {}).get("bursts", []):
            by_group[row[0]].append(row)
        shown = {row["exe"].lower(): row["name"] for row in recent}
        out = []
        for group, rows in by_group.items():
            interval = periodic([row[2] for row in rows])
            if interval is None:
                continue
            exe = rows[-1][1]
            ignored = group in settings.ignore
            each = sum(row[4] for row in rows) / len(rows)
            out.append({"key": group, "exe": exe, "name": shown.get(group) or describe_process(exe, None, 0),
                        "count": len(rows), "intervalMinutes": round(interval), "eachBytes": round(each),
                        "last": rows[-1][2] * 60, "ignored": ignored, "level": "ok" if ignored else "warn",
                        "category": kind_of(exe)})
        return sorted(out, key=lambda row: -row["count"] * row["eachBytes"])

    def _strongest(self, recent: list[dict]) -> Iterable[tuple[ProcessReading, dict]]:
        by_key = {f"{p.pid}:{p.created}": p for p in self.processes.values()}
        return [(by_key[row["key"]], row) for row in sorted(recent, key=lambda row: (LEVEL[row["level"]], row["write"]))]

    def _daily_processes(self, today, count, grouped, settings) -> list[dict]:
        combined = {}
        for offset in reversed(range(count)):
            for key, (read, write, mask, exe, pid, system) in self.days.get(
                today - timedelta(days=offset), {}
            ).get("processes", {}).items():
                row = combined.setdefault(key, [0, 0, 0, exe, pid, system])
                row[0] += read
                row[1] += write
                row[2] += mask.bit_count()
                row[4] = pid
                row[5] = row[5] or system
        out = []
        for key, (read, write, active, exe, pid, system) in combined.items():
            recent = grouped.get(key, {})
            flags = list(recent.get("flags", []))
            for flag, present in (("system", system), ("ignored", key in settings.ignore), ("known", key in KNOWN)):
                if present and flag not in flags:
                    flags.append(flag)
            out.append({"key": key, "name": recent.get("name") or describe_process(exe, None, pid),
                        "exe": exe, "pid": recent.get("pid", pid), **totals(read, write, active),
                        "idleShare": recent.get("idleShare", 0), "level": recent.get("level", "ok"),
                        "flags": flags, "known": KNOWN.get(key), "reasons": recent.get("reasons", []),
                        "category": None if system else recent.get("category") or kind_of(exe)})
        return out

    def alerts(self, now: float, settings: DiskIoSettings, disks: list[dict], processes: list[dict],
               patterns: Iterable[dict] = ()) -> list[str]:
        """記下等級升高的事件，回傳今天還沒通知過的訊息。"""
        messages = self._pattern_alerts(now, settings, patterns)
        today = day_at(now)
        strongest = {}
        for p, row in self._strongest(processes):
            strongest[p.group] = row
        top = min((row for row in processes if row["write"] > 0), key=rank, default=None)
        levels = {key: level for key, level in self.levels.items() if key[0] == "periodic"}
        for kind, rows in (("disk", ((d["id"], d) for d in disks)), ("process", strongest.items())):
            for key, row in rows:
                level = row["level"]
                levels[kind, key] = level
                if LEVEL[level] <= LEVEL[self.levels.get((kind, key), "ok")]:
                    continue
                text = "".join(row["reasons"])
                if kind == "disk" and row.get("writers"):
                    text += "同一段時間寫最多的程式：" + "、".join(map(writer_text, row["writers"])) + "。"
                elif kind == "disk" and top is not None:
                    text += f"同一段時間寫最多的程式：{top['name']}。"
                day = self._day(today)
                # 事件記錄不存附帶腳本名稱的顯示文字。
                name = row["name"] if kind == "disk" else row["exe"] or f"程式 {row['pid']}"
                saved_text = text
                if kind == "disk" and row.get("writers"):
                    saved_text = "".join(row["reasons"]) + "同一段時間寫最多的程式：" + "、".join(
                        writer_text({**w, "name": w["exe"]}) for w in row["writers"]) + "。"
                elif kind == "disk" and top is not None:
                    saved_text = "".join(row["reasons"]) + (
                        f"同一段時間寫最多的程式：{top['exe'] or '程式 ' + str(top['pid'])}。")
                day["alerts"].append({"time": now, "kind": kind, "id": key, "name": name,
                                      "level": level, "text": saved_text})
                notice = f"{kind}:{key}"
                if settings.notify and notice not in day["notified"]:
                    day["notified"].append(notice)
                    messages.append(f"{row['name']}：{text}")
        self.levels = levels
        return messages

    def _pattern_alerts(self, now: float, settings: DiskIoSettings, patterns: Iterable[dict]) -> list[str]:
        """定期大量寫入：一天一個程式記一次、通知一次。"""
        today, messages = day_at(now), []
        current = {}
        for row in patterns:
            current["periodic", row["key"]] = row["level"]
            if LEVEL[row["level"]] <= LEVEL[self.levels.get(("periodic", row["key"]), "ok")]:
                continue
            text = pattern_text(row)
            day = self._day(today)
            day["alerts"].append({"time": now, "kind": "periodic", "id": row["key"], "name": row["exe"],
                                  "level": row["level"], "text": pattern_text({**row, "name": row["exe"]})})
            notice = f"periodic:{row['key']}"
            if settings.notify and notice not in day["notified"]:
                day["notified"].append(notice)
                messages.append(f"{row['name']}：{text}")
        self.levels = {**{k: v for k, v in self.levels.items() if k[0] != "periodic"}, **current}
        return messages


def top_writers(recent: list[dict], count: int = 3) -> list[dict]:
    """最近 1 小時寫最多的程式（硬碟有警示時附在硬碟卡上）。同名的程序合起來（Discord 有好幾個），
    exe 給存檔的事件記錄用（那裡不留腳本名稱）；
    分鐘數取最多的那個；系統程式不列（快取寫回看不出是誰）、不到 10 MB 不列。
    程式的計數分不出寫到哪顆硬碟，畫面要寫「同一段時間」，不能說是寫這顆的。
    2026-12-13 真機：C 槽的「60 分鐘都在寫」是 Discord 一直在寫，量大多是排程的 powershell 8 分鐘寫了 10 GB，
    只看硬碟卡看不出來。"""
    merged: dict[str, dict] = {}
    for row in recent:
        if "system" in row["flags"]:
            continue
        item = merged.setdefault(row["name"], {"name": row["name"], "exe": row["exe"] or f"程式 {row['pid']}",
                                               "write": 0, "activeMinutes": 0})
        item["write"] += row["write"]
        item["activeMinutes"] = max(item["activeMinutes"], row["activeMinutes"])
    rows = sorted((r for r in merged.values() if r["write"] >= 10 * MB), key=lambda r: (-r["write"], r["name"]))
    return rows[:count]


CATEGORY_TEXT = {"update": "Windows 安裝更新時", "install": "下載或安裝時", "copy": "複製或解壓縮大檔時"}


def merge_writers(recent: list[dict], services: dict[int, tuple[str, ...]]) -> list[dict]:
    """判斷狀況用：同名的程序合起來（寫入、持續寫入相加），帶上是不是系統程式與 svchost 的服務。"""
    merged: dict[str, dict] = {}
    for row in recent:
        system = "system" in row["flags"]
        item = merged.setdefault(row["name"], {"name": row["name"], "exe": row["exe"], "write": 0, "steady": 0,
                                               "activeMinutes": 0, "system": system, "services": ()})
        item["write"] += row["write"]
        item["steady"] += row["steady"]
        item["activeMinutes"] = max(item["activeMinutes"], row["activeMinutes"])
        item["services"] = tuple(dict.fromkeys(item["services"] + services.get(row["pid"], ())))
    return list(merged.values())


def merge_rows(recent: list[dict]) -> list[dict]:
    """「誰在寫」1 小時的排行：同名的程序合成一列（Chrome、Discord 有好幾個），今天、7 天本來就照執行檔合計。
    量相加、分鐘數取最多的那個，等級與說明用最嚴重（再來是寫最多）的那個程序。"""
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in recent:
        groups[row["name"]].append(row)
    out = []
    for rows in groups.values():
        lead = min(rows, key=lambda row: (-LEVEL[row["level"]], *rank(row)))
        if len(rows) > 1:
            lead = {**lead, **{field: sum(row[field] for row in rows) for field in ("read", "write", "steady")},
                    "activeMinutes": max(row["activeMinutes"] for row in rows), "count": len(rows),
                    "flags": list(dict.fromkeys(flag for row in rows for flag in row["flags"]))}
        out.append(lead)
    return out


def hour_text(found: dict, write: float, active: int, idle_active: int, memory_load: float | None) -> str:
    """硬碟卡的一句話：照狀況說明最近 1 小時。"""
    kind, lead = found["kind"], found["lead"]
    name = lead["name"] if lead else None
    if found["level"] != "ok":
        idle = "（電腦閒置時也在寫）" if active and idle_active * 2 >= active else ""
        text = (f"最近 1 小時持續寫入約 {found['steady'] / GB:.1f} GB（總共 {write / GB:.1f} GB），"
                f"60 分鐘裡有 {active} 分鐘在寫{idle}。")
        if kind == "sustained-one":
            return text + f"主要是 {name} 在寫。"
        if kind == "sustained-many":
            return text + "沒有單一程式佔一半以上，看下面寫最多的程式。"
        if kind == "paging":
            return text + (f"實體記憶體用了 {memory_load:.0f}%，System 一直在寫，多半是分頁檔；"
                           "關掉用不到的程式或加記憶體可以減少。")
        return text + "大多記在 System 名下（快取、對應檔寫回），看不出是哪個程式。"
    text = (f"最近 1 小時寫了 {write / GB:.1f} GB，大多是短時間寫的（持續寫入只有約 {found['steady'] / GB:.1f} GB），"
            "不算長時間大量寫入。")
    if name is None:
        return text
    return text + f"寫最多的是 {name}" + (f"，{CATEGORY_TEXT[kind]}會這樣。" if kind in CATEGORY_TEXT else "。")


def pattern_text(row: dict) -> str:
    each = row["eachBytes"]
    amount = f"{each / GB:.1f} GB" if each >= 100 * MB else f"{each / MB:.0f} MB"
    return (f"今天已經 {row['count']} 次短時間大量寫入，每次約 {amount}、大約每 {row['intervalMinutes']} 分鐘一次"
            "（像排程的備份或同步）。")


def writer_text(row: dict) -> str:
    write = row["write"]
    amount = f"{write / GB:.1f} GB" if write >= 100 * MB else f"{write / MB:.0f} MB"
    minutes = f"（{row['activeMinutes']} 分鐘）" if row["activeMinutes"] else ""
    return f"{row['name']} {amount}{minutes}"


def rank(row: dict) -> tuple:
    return -row["write"], -row["read"], row["key"]


def hourly_level(write: float, active: int, warn: float, hot: float) -> str:
    if active < 45 or write < warn * GB:
        return "ok"
    return "hot" if write >= hot * GB else "warn"
