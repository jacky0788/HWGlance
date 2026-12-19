"""高寫入是哪種狀況（SPEC D38）。純函式：分鐘量、程式清單都由 tracker 算好傳進來。

為什麼要分：2026-12-13 與 12-18 兩次真機的「注意」都是「一個程式幾分鐘內寫很多」（排程備份、Windows 更新）
加上「很多程式零星地寫，湊滿 45 分鐘」，兩件不相干的事被當成持續大量寫入。所以：
- 持續寫入量＝每分鐘寫入量的中位數 × 60：幾分鐘的爆量拉不高它，閒置時一直在寫的會整段算進去。
- 警示只看持續寫入量；爆量照執行檔分成 Windows 更新、下載安裝、複製、其他，只顯示不通知。
- 同一個程式一天爆量好幾次、間隔差不多（排程），另外記成「定期大量寫入」。
"""
from __future__ import annotations

import re
from statistics import median, median_low

GB = 10**9
MB = 10**6

# Windows 更新：元件安裝、更新協調、背景下載（svchost 看它跑的服務）。
UPDATE_EXES = frozenset({"tiworker.exe", "trustedinstaller.exe", "mousocoreworker.exe", "usoclient.exe",
                         "wuauclt.exe", "sihclient.exe", "setuphost.exe", "windows10upgraderapp.exe",
                         "mpcmdrun.exe"})
UPDATE_SERVICES = frozenset({"wuauserv", "bits", "dosvc", "usosvc", "trustedinstaller", "waasmedicsvc"})
# 下載或安裝：遊戲平台、安裝程式、套件管理。
INSTALL_EXES = frozenset({"steam.exe", "steamservice.exe", "epicgameslauncher.exe", "battle.net.exe",
                          "eadesktop.exe", "eabackgroundservice.exe", "upc.exe", "ubisoftconnect.exe",
                          "galaxyclient.exe", "msiexec.exe", "winget.exe", "appinstaller.exe", "pip.exe",
                          "uv.exe", "ollama.exe"})
INSTALL_SERVICES = frozenset({"appxsvc", "installservice", "msiserver"})
INSTALL_NAME = re.compile(r"(setup|install|updat)", re.I)
# 複製、解壓縮。
COPY_EXES = frozenset({"explorer.exe", "robocopy.exe", "xcopy.exe", "teracopy.exe", "fastcopy.exe", "7z.exe",
                       "7zg.exe", "7zfm.exe", "winrar.exe", "rar.exe", "bandizip.exe", "nanazipg.exe"})

TITLES = {
    "sustained-one": "有程式一直在寫",
    "sustained-many": "很多程式一起持續寫入",
    "sustained-system": "系統一直在寫（快取寫回，看不出是誰）",
    "paging": "記憶體不夠，正在寫分頁檔",
    "update": "Windows 更新中",
    "install": "下載或安裝中",
    "copy": "複製或解壓縮檔案",
    "burst": "短時間大量寫入",
    "periodic": "定期大量寫入",
    "today": "今天寫入超過每天額度",
    "wear": "近 7 天寫入超過每天額度",
}
PAGING_LOAD = 90          # 實體記憶體用了幾 % 以上，System 一直寫才算分頁檔
BURST_MINUTE = 20 * MB    # 一分鐘寫這麼多以上算爆量的一分鐘
BURST_MIN_TOTAL = GB      # 一段爆量至少這麼多才記
BURST_GAP = 2             # 中間停幾分鐘以內還算同一段
PERIODIC_COUNT = 3
PERIODIC_SPREAD = 0.3     # 每段間隔離中位數 ±30% 以內
PERIODIC_MIN_INTERVAL = 20


def steady(per_minute: list[float], window: int = 60) -> float:
    """每分鐘寫入量的中位數 × 視窗長度；沒資料的分鐘算 0。"""
    values = list(per_minute) + [0.0] * max(0, window - len(per_minute))
    return median_low(values) * window if values else 0.0      # 剛好一半在寫時取低的，不往上算


def kind_of(exe: str, services: tuple[str, ...] = ()) -> str | None:
    """執行檔（svchost 再看服務）屬於哪種會短時間大量寫入的工作。"""
    name = exe.lower()
    lowered = {s.lower() for s in services}
    if name in UPDATE_EXES or lowered & UPDATE_SERVICES:
        return "update"
    if name in INSTALL_EXES or lowered & INSTALL_SERVICES or (name != "svchost.exe" and INSTALL_NAME.search(name)):
        return "install"
    if name in COPY_EXES:
        return "copy"
    return None


def classify_hour(disk_minutes: list[float], writers: list[dict], warn_gb: float, hot_gb: float,
                  memory_load: float | None = None) -> dict | None:
    """一顆 SSD 最近 60 分鐘。writers：{name, exe, write, steady, activeMinutes, system, services}，同名已合計。
    回傳 {kind, level, steady, burst, lead}；沒什麼好說的回傳 None。"""
    total = sum(disk_minutes)
    amount = steady(disk_minutes)
    if amount >= warn_gb * GB:
        level = "hot" if amount >= hot_gb * GB else "warn"
        top = max(writers, key=lambda w: (w["steady"], w["write"]), default=None)
        if top is not None and top["system"]:
            kind = "paging" if memory_load is not None and memory_load >= PAGING_LOAD else "sustained-system"
        elif top is not None and top["steady"] >= 0.5 * amount:
            kind = "sustained-one"
        else:
            kind = "sustained-many"
        return {"kind": kind, "level": level, "steady": amount, "burst": max(0.0, total - amount), "lead": top}
    if total >= warn_gb * GB:
        # 挑爆量的部分最多的（寫入量減掉持續寫入量）：一直在寫的程式不是這段爆量的原因
        candidates = [w for w in writers if not w["system"] and w["write"] - w["steady"] > 0]
        top = max(candidates, key=lambda w: w["write"] - w["steady"], default=None)
        kind = (kind_of(top["exe"], tuple(top.get("services", ()))) if top else None) or "burst"
        return {"kind": kind, "level": "ok", "steady": amount, "burst": max(0.0, total - amount), "lead": top}
    return None


def find_bursts(minute_writes: dict[int, float], first: int, current: int) -> list[tuple[int, int, float]]:
    """一個程式在 [first, current) 裡已經結束的爆量：(開始分鐘, 結束分鐘, 位元組)。
    開頭貼著視窗起點的不算（可能更早就開始，下次會用不同的開始分鐘重複記）。"""
    runs, start, end, amount, gap = [], None, None, 0.0, 0
    for minute in range(first, current):
        value = minute_writes.get(minute, 0.0)
        if value >= BURST_MINUTE:
            if start is None:
                start, amount = minute, 0.0
            end, gap = minute, 0
            amount += value
        elif start is not None:
            gap += 1
            amount += value
            if gap > BURST_GAP:
                runs.append((start, end, amount))
                start, gap = None, 0
    # 還沒結束的那段（current 前 BURST_GAP 分鐘內還在寫）不記
    return [(s, e, a) for s, e, a in runs if s > first and a >= BURST_MIN_TOTAL]


def periodic(starts: list[int]) -> float | None:
    """開始分鐘清單 → 間隔差不多就回傳間隔（分鐘），否則 None。"""
    starts = sorted(set(starts))
    if len(starts) < PERIODIC_COUNT:
        return None
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    middle = median(gaps)
    if middle < PERIODIC_MIN_INTERVAL:
        return None
    if all(abs(gap - middle) <= PERIODIC_SPREAD * middle for gap in gaps):
        return middle
    return None
