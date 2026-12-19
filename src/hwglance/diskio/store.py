"""每日讀寫記錄，限定在 diskio 資料夾。"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import date, timedelta
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile

from .tracker import empty_day

log = logging.getLogger(__name__)
DAY_FILE = re.compile(r"\d{4}-\d{2}-\d{2}\.json")


def _number(value: object) -> bool:
    return type(value) in (int, float) and 0 <= value <= 10**30 and isfinite(value)


def _pair(pair: object) -> bool:
    return isinstance(pair, list) and len(pair) == 2 and all(_number(n) for n in pair)


def _smart(values: object) -> bool:
    return (isinstance(values, list) and len(values) == 3 and _number(values[0]) and _number(values[1])
            and (values[2] is None or _number(values[2])))


def _mask(value: object) -> bool:
    return type(value) is int and 0 <= value < 1 << 1440


def _disk(row: object) -> bool:
    return (isinstance(row, dict) and isinstance(row.get("name"), str) and _mask(row.get("active"))
            and isinstance(hours := row.get("hours"), list) and len(hours) == 24 and all(map(_pair, hours))
            and all(_smart(row[field]) for field in ("smartRead", "smartWrite") if field in row))


def _process(row: object) -> bool:
    return (isinstance(row, list) and len(row) == 6 and _number(row[0]) and _number(row[1]) and _mask(row[2])
            and isinstance(row[3], str) and type(row[4]) is int and isinstance(row[5], bool))


def _alert(row: object) -> bool:
    return (isinstance(row, dict) and _number(row.get("time")) and row.get("kind") in ("disk", "process", "periodic")
            and row.get("level") in ("warn", "hot")
            and all(isinstance(row.get(key), str) for key in ("id", "name", "text")))


def _burst(row: object) -> bool:
    return (isinstance(row, list) and len(row) == 5 and isinstance(row[0], str) and isinstance(row[1], str)
            and type(row[2]) is int and type(row[3]) is int and _number(row[4]))


def _valid(data: object) -> bool:
    return (isinstance(data, dict) and isinstance(data.get("disks"), dict) and isinstance(data.get("processes"), dict)
            and all(map(_disk, data["disks"].values())) and all(map(_process, data["processes"].values()))
            and _pair(data.get("other")) and isinstance(data.get("alerts"), list) and all(map(_alert, data["alerts"]))
            and isinstance(data.get("notified"), list) and all(isinstance(n, str) for n in data["notified"])
            # 2026-12-18 以前的檔沒有 bursts（SPEC D38）
            and isinstance(data.get("bursts", []), list) and all(map(_burst, data.get("bursts", []))))


def compact(data: dict) -> dict:
    rows = sorted(data["processes"].items(), key=lambda item: (-item[1][1], -item[1][0], item[0]))
    rest = rows[50:]
    return {**data, "processes": dict(rows[:50]),
            "other": [data["other"][i] + sum(row[i] for _, row in rest) for i in (0, 1)]}


class DiskIoStore:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def load(self, day: date) -> dict | None:
        path = self.folder / f"{day.isoformat()}.json"
        try:
            if path.is_symlink():
                raise ValueError("記錄是符號連結")
            data = json.loads(path.read_text(encoding="utf-8"))
            if not _valid(data):
                raise ValueError("記錄格式不對")
        except FileNotFoundError:
            return None
        except (OSError, ValueError, RecursionError) as exc:
            log.warning("讀不到硬碟讀寫記錄 %s：%s", day, exc)
            return None
        return {key: data.get(key, default) for key, default in empty_day().items()}

    def save(self, day: date, data: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{day.isoformat()}.json"
        # 暫存檔跟正式檔在同一磁碟。即使上次寫到一半中斷，下次也能存。
        handle = NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.folder, suffix=".tmp", delete=False)
        temp = Path(handle.name)
        try:
            with handle:
                json.dump(compact(data), handle, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)

    def prune(self, today: date) -> None:
        cutoff = today - timedelta(days=89)
        try:
            files = list(self.folder.iterdir())
        except FileNotFoundError:
            return
        except OSError as exc:
            log.warning("掃描舊的硬碟讀寫記錄失敗：%s", exc)
            return
        for path in files:
            if not DAY_FILE.fullmatch(path.name) or path.is_symlink() or not path.is_file():
                continue
            try:
                day = date.fromisoformat(path.stem)
            except ValueError:
                continue
            if day < cutoff:
                try:
                    path.unlink()
                except OSError:
                    log.warning("清理舊的硬碟讀寫記錄失敗：%s", day)
