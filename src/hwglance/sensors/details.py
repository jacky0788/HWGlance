"""點硬體跳出的「詳細資訊」：一個硬體的所有讀數＋規格，分成幾段（規格、溫度、負載…），每項中文名稱與單位，
專有名詞附一句說明。純函式、不碰硬體，tests/test_details.py 用示範資料測。

輸出就是 GET /api/device?id= 的內容（欄位改了要同步 frontend/src/types.ts 的 DeviceDetail）：
    {id, kind, name, sub, sections: [{title, note?, info?, measure?, facts?, rows?, table?, bars?, ranking?}]}
    row     = {label, value, unit?, note?, info?, temp?, level?, warm?, hot?, min?, max?, measure?}
              溫度一律 °C、temp: true（前端換 °F）；warm、hot 是偏高、過熱的門檻，畫橫條用（跟快照的一樣）
    table   = {columns: [{label, unit?, temp?}], rows: [{label, cells: [...]}]}
    bars    = {label, unit, max, dense?, items: [{label, value}]}   dense：名稱只是編號（各執行緒），排成一排直條
note 是解釋名詞的話，前端預設收起來，按「說明」才顯示；info 是這一台的事實（約幾天、低於幾 % 要注意），一直顯示（SPEC D43）。
facts: true 是不會變的規格，前端排成標題下面的一條。跟標題重複的型號不列。
    ranking = {total?: {value, unit}, items: [{label, note, value, unit, share, process?: {pid, created}}],
               summary?: [{label, value, unit, note?}]}
              排行（顯存被誰佔用），share 是佔總量幾成；process 有的才有「關閉」按鈕（processes.py）；
              summary 把排行補到等於「已用」（SPEC D40），最後一行是合計
measure 是這段量的是什麼（temp、load、clock、power、fan、data、flow），前端照它配圖示；
「其他讀數」什麼都有，改成每一行自己帶 measure。
挑剩的感測器放在最後的「其他讀數」，新硬體的讀數也不會漏掉。
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable

from .labels import label
from .model import RawHardware, RawSensor
from .normalize import (CPU_HEADLINE, DISTANCE, STORAGE_HEADLINE, VRAM_SLACK, cpu_tjmax, fan_percent, possible, shown_max,
                        shown_min, valid_temp)

UNITS = {"Voltage": "V", "Current": "A", "Power": "W", "Clock": "MHz", "Load": "%", "Frequency": "Hz", "Fan": "RPM",
         "Flow": "L/h", "Control": "%", "Level": "%", "Data": "GB", "SmallData": "MB", "Throughput": "B/s",
         "TimeSpan": "s", "Timing": "ns", "Energy": "mWh", "Noise": "dBA", "Humidity": "%"}
DIGITS = {"Voltage": 3, "Current": 2, "Power": 1, "Clock": 0, "Load": 0, "Fan": 0, "Control": 0, "Level": 0, "Factor": 0,
          "SmallData": 0}
MEASURES = {"Temperature": "temp", "Load": "load", "Clock": "clock", "Power": "power", "Voltage": "power",
            "Current": "power", "Energy": "power", "Fan": "fan", "Control": "fan", "Flow": "fan", "Data": "data",
            "SmallData": "data", "Throughput": "flow"}   # 感測器種類 → 量的是什麼（「其他讀數」每一行用）
MEDIA_NAMES = {"nvme": "NVMe SSD", "ssd": "SATA SSD", "hdd": "機械硬碟"}
DISK_BUSY_NOTE = "讀取、寫入忙碌把同時排隊的時間加在一起，排隊多時會比「忙碌」高；硬碟忙不忙看「忙碌」"
PCIE_NOTE = "顯示卡跟主機板之間的資料量"
PCIE_NOTE_NVIDIA = PCIE_NOTE + "；超過約 4.3 GB/s 時讀取程式庫會溢位，數字會比實際小"   # LHM 0.9.6：uint 的 KB/s × 1024
PROCESS_MIN_BYTES = 100 * 2**20               # 顯存被誰佔用：只列超過 100 MB 的程式（使用者 2026-10-31）
NOT_CONNECTED, STOPPED = "沒接", "停轉"          # 風扇表的轉速那一格
HEALTH_NAMES = {"healthy": "良好", "warning": "警告", "unhealthy": "不良"}

CPU_HEAD_NOTES = {  # CPU 主溫度：(括號裡的名稱, 說明)
    "Core (Tctl/Tdie)": ("Tctl/Tdie", "AMD 官方的 CPU 溫度，已經平滑過；總覽與系統匣顯示的就是這個"),
    "Core (Tctl)": ("Tctl", "AMD 的控制溫度，有些型號會加偏移量，比實際高"),
    "Core (Tdie)": ("Tdie", "CPU 晶片的實際溫度"),
    "CPU Package": ("封裝", "整顆 CPU 最熱的地方；總覽與系統匣顯示的就是這個"),
    "Core Max": ("核心最高", "所有核心裡最熱的一個"),
    "Core Average": ("核心平均", "所有核心的平均"),
}
CORE_COLUMNS = (  # 每個核心一列的表：(感測器種類, 名稱樣式, 欄名, 單位, 小數位)；Intel 混合架構是 P-Core／E-Core
    ("Temperature", r"(?:CPU |[PE]-)?Core #(\d+)", "溫度", "°C", 0),
    ("Clock", r"(?:CPU |[PE]-)?Core #(\d+)", "時脈", "MHz", 0),
    ("Clock", r"Core #(\d+) \(Effective\)", "實際時脈", "MHz", 0),
    ("Factor", r"Core #(\d+)", "倍頻", "", 1),
    ("Power", r"Core #(\d+) \(SMU\)", "功耗", "W", 1),
    ("Voltage", r"Core #(\d+) VID", "VID", "V", 3),
    ("Voltage", r"(?:CPU |[PE]-)?Core #(\d+)", "電壓", "V", 3),
)
CORE_KINDS = {"P": (0, "效能核"), "E": (1, "節能核"), None: (0, "核心")}   # 表裡的順序與名稱
GPU_ENGINES = (  # 顯示卡各部分的負載：(名稱, 感測器名稱樣式)；同一種有好幾個（D3D Copy）取最高
    ("3D", r"D3D 3D"), ("影片編碼", r"D3D Video Encode.*"), ("影片解碼", r"D3D Video Decode.*"),
    ("複製", r"D3D Copy.*"), ("顯存控制器", r"GPU Memory Controller"), ("影片引擎", r"GPU Video Engine"),
    ("PCIe 匯流排", r"GPU Bus"),
)
BOARD_TEMPS = {  # 主機板溫度：(中文, 說明)
    "Motherboard": ("主機板", "主機板上的溫度感測器"),
    "System": ("主機板", "主機板上的溫度感測器"),
    "Chipset": ("晶片組", "主機板晶片組的溫度"),
    "PCH": ("晶片組", "主機板晶片組的溫度"),
    "CPU": ("CPU（主機板量）", "主機板感測器量到的 CPU 溫度，跟 CPU 自己回報的不一樣是正常的"),
    "VRM": ("供電", "CPU 供電模組的溫度"),
    "VRM MOS": ("供電", "CPU 供電模組的溫度"),
}
VOLTAGES = {  # 主機板電壓：(中文, 說明)
    "Vcore": ("CPU 核心", "主機板供給 CPU 核心的電壓"),
    "AVSB": ("待機 3.3V", "關機時也有電的待機電源"),
    "+3V Standby": ("待機 3V", None),
    "CMOS Battery": ("主機板電池", "保存 BIOS 設定的鈕扣電池"),
    "CPU Termination": ("CPU 終端（VTT）", "CPU 與記憶體之間傳訊號用的電壓"),
}


Limits = dict[str, dict]     # 溫度感測器 id → 快照裡的那個溫度（level、warm、hot）


def _round(v: float | None, digits: int) -> float | int | None:
    if v is None:
        return None
    return round(v, digits) if digits else round(v)


def _scaled(s: RawSensor) -> tuple[float | int | None, str]:
    """數值＋單位；太大的資料量、傳輸量換成好讀的單位。"""
    v = s.value
    if s.type == "Data" and v is not None and v >= 1000:
        return round(v / 1000, 1), "TB"
    if s.type == "SmallData" and v is not None and v >= 1024:
        return round(v / 1024, 1), "GB"
    if s.type == "Throughput" and v is not None:
        for size, unit in ((1e9, "GB/s"), (1e6, "MB/s"), (1e3, "KB/s")):
            if v >= size:
                return round(v / size, 1), unit
        return round(v), "B/s"
    return _round(v, DIGITS.get(s.type, 1)), UNITS.get(s.type, "")


def _row(title: str, value: float | int | str | None, unit: str = "", note: str | None = None,
         info: str | None = None) -> dict:
    row: dict = {"label": title, "value": value}
    if unit:
        row["unit"] = unit
    if note:
        row["note"] = note
    if info:
        row["info"] = info
    return row


def _model(dev: dict, name: str) -> dict | None:
    """型號：視窗標題已經寫了就不重複。"""
    return None if name.strip().lower() in dev["name"].lower() else _row("型號", name)


def _reading(s: RawSensor | None, title: str | None = None, note: str | None = None, info: str | None = None) -> dict | None:
    """一個感測器變成一行；沒有這個感測器就不列。"""
    if s is None:
        return None
    value, unit = _scaled(s)
    return _row(title or label(s.type, s.name), value, unit, note, info)


def _temp(s: RawSensor | None, title: str | None, limits: Limits, note: str | None = None,
          like: RawSensor | None = None) -> dict | None:
    """like：自己不分等級的溫度（CCD 瞬間值）借誰的門檻畫橫條；數字照樣不上色。"""
    if s is None or not valid_temp(s):
        return None
    row = {"label": title or label("Temperature", s.name), "value": _round(s.value, 1), "unit": "°C", "temp": True,
           "min": _round(shown_min(s), 1), "max": _round(shown_max(s), 1)}
    own = limits.get(s.id)
    if own:
        row["level"] = own["level"]
    scale = own or (limits.get(like.id) if like is not None else None)
    if scale:
        row["warm"], row["hot"] = scale["warm"], scale["hot"]
    if note:
        row["note"] = note
    return row


def _limit(s: RawSensor | None, title: str, note: str) -> dict | None:
    """硬碟自己回報的警告／危險溫度：是門檻不是讀數，不給最低最高、不分等級。"""
    if s is None or not s.value or s.value <= 0:
        return None
    return {"label": title, "value": _round(s.value, 0), "unit": "°C", "temp": True, "note": note}


def _section(title: str, rows: Iterable[dict | None] = (), note: str | None = None, *, info: str | None = None,
             measure: str | None = None, facts: bool = False, table: dict | None = None, bars: dict | None = None, ranking: dict | None = None,
             keep: bool = False) -> dict | None:
    """沒有內容的段落不列；keep=True 時只有說明也列（例如「目前沒有程式超過 100 MB」）。"""
    rows = [r for r in rows if r is not None]
    if not rows and table is None and bars is None and ranking is None and not keep:
        return None
    sec: dict = {"title": title}
    if note:
        sec["note"] = note
    if info:
        sec["info"] = info
    if facts:
        sec["facts"] = True
    if measure:
        sec["measure"] = measure
    if rows:
        sec["rows"] = rows
    if table is not None:
        sec["table"] = table
    if bars is not None:
        sec["bars"] = bars
    if ranking is not None:
        sec["ranking"] = ranking
    return sec


def _bytes(n: float) -> tuple[float | int, str]:
    return (round(n / 2**30, 1), "GB") if n >= 2**30 else (round(n / 2**20), "MB")


class _Picker:
    """從硬體（含子硬體）挑感測器；挑過的記下來，剩下的放進「其他讀數」。"""

    def __init__(self, parts: Iterable[RawHardware]) -> None:
        self.sensors = [s for hw in parts for part in hw.walk() for s in part.sensors]
        self._used: set[int] = set()

    def one(self, sensor_type: str, *names: str) -> RawSensor | None:
        for name in names:
            for s in self.sensors:
                if s.type == sensor_type and s.name == name and id(s) not in self._used:
                    self._used.add(id(s))
                    return s
        return None

    def many(self, sensor_type: str, pattern: str = r".*") -> list[RawSensor]:
        rx = re.compile(pattern + r"\Z")
        found = [s for s in self.sensors if s.type == sensor_type and id(s) not in self._used and rx.match(s.name)]
        self._used.update(id(s) for s in found)
        return found

    def rest(self) -> list[RawSensor]:
        return [s for s in self.sensors if id(s) not in self._used]


def _others(p: _Picker, limits: Limits) -> dict | None:
    rows = []
    for s in p.rest():
        if s.type == "Temperature":
            rows.append(_temp(s, None, limits))
        elif (row := _reading(s)) is not None:
            if s.type in MEASURES:
                row["measure"] = MEASURES[s.type]
            rows.append(row)
    return _section("其他讀數", rows, "沒有歸類的感測器，認不得的名稱照硬體回報的原文")


def _fan_table(p: _Picker) -> dict | None:
    fans = p.many("Fan")
    controls = {s.name: s for s in p.many("Control")}
    rows = []
    for f in fans:
        c = controls.pop(f.name, None)
        unplugged = (f.value or 0) <= 0 and (f.max or 0) <= 0
        speed = NOT_CONNECTED if unplugged else STOPPED if (f.value or 0) <= 0 else _round(f.value, 0)
        rows.append({"label": label("Fan", f.name),
                     "cells": [speed, None if unplugged else _round(fan_percent(f.name, c), 0)]})
    for name, c in controls.items():                  # 只有輸出、沒有轉速的
        rows.append({"label": label("Fan", name), "cells": [None, _round(c.value, 0)]})
    if not rows:
        return None
    rows.sort(key=lambda row: row["cells"][0] == NOT_CONNECTED)      # 沒接的排最後，其他照原來的順序
    return {"columns": [{"label": "轉速", "unit": "RPM"}, {"label": "輸出", "unit": "%"}], "rows": rows}


def _size(n: int) -> str:
    """快取大小：Intel 混合架構加起來常不是整數 MB（12700H 的 L1 是 1,248 KB），MB 取到小數一位。"""
    return f"{round(n / 2**20, 1):g} MB" if n >= 2**20 else f"{n // 1024} KB"


def _caches(caches: dict) -> str:
    return "・".join(f"L{int(lvl)} {_size(size)}" for lvl, size in sorted(caches.items(), key=lambda kv: int(kv[0])))


def _board_cpu(tree: list[RawHardware]) -> RawSensor | None:
    """主機板感測器量到的 CPU 溫度（放進 CPU 的詳細資訊對照）。"""
    for hw in tree:
        if hw.type == "Motherboard":
            for part in hw.walk():
                for s in part.sensors:
                    if s.type == "Temperature" and s.name == "CPU":
                        return s
    return None


def _per_core(p: _Picker) -> dict | None:
    columns: list[dict] = []
    cores: dict[tuple[int, int, str], dict[int, float | int | None]] = {}   # (順序, 編號, 名稱) → {欄: 值}
    for sensor_type, pattern, title, unit, digits in CORE_COLUMNS:
        found = p.many(sensor_type, pattern)
        if not found:
            continue
        col = len(columns)
        columns.append({"label": title, **({"unit": unit} if unit else {}), **({"temp": True} if unit == "°C" else {})})
        for s in found:
            if sensor_type == "Temperature" and not valid_temp(s):
                continue
            m = re.search(r"(?:([PE])-)?Core #(\d+)", s.name)
            order, word = CORE_KINDS[m.group(1)]        # 效能核 1 與節能核 1 是不同的核心，不能疊在一起
            cores.setdefault((order, int(m.group(2)), word), {})[col] = _round(s.value, digits)
    if not columns:
        return None
    return {"columns": columns,
            "rows": [{"label": f"{word} {n}", "cells": [cells.get(i) for i in range(len(columns))]}
                     for (_, n, word), cells in sorted(cores.items())]}


def _cpu(dev: dict, parts: list[RawHardware], tree: list[RawHardware], specs: dict,
         limits: Limits) -> list[dict | None]:
    p = _Picker(parts)
    cpu, caches = specs.get("cpu") or {}, specs.get("caches") or {}
    spec = [
        _row("腳位", cpu["socket"]) if cpu.get("socket") else None,
        _row("核心／執行緒", f'{cpu["cores"]} 核心、{cpu["threads"]} 執行緒') if cpu.get("cores") and cpu.get("threads") else None,
        _row("最高時脈", round(cpu["maxMHz"] / 1000, 2), "GHz", "BIOS 回報的值，不一定等於官方規格") if cpu.get("maxMHz") else None,
        _row("快取", _caches(caches)) if caches else None,
    ]
    temps = []
    head = p.one("Temperature", *CPU_HEADLINE)
    if head is not None:
        short, note = CPU_HEAD_NOTES.get(head.name, (label("Temperature", head.name), None))
        temps.append(_temp(head, f"CPU 溫度（{short}）", limits, note))
    temps.append(_temp(_board_cpu(tree), "主機板量的 CPU 溫度", limits, "主機板感測器量到的，跟 CPU 自己回報的不一樣是正常的"))
    cores = _per_core(p)                                 # 先挑：Intel 每個核心的溫度放進核心的表，不要在溫度那段列十幾行
    p.many("Temperature", r".*" + re.escape(DISTANCE))   # Intel 每個核心「離 TjMax 還差幾度」：不是溫度，換成下面那一行
    tjmax = cpu_tjmax(parts[0])
    if tjmax is not None:
        temps.append({"label": "降頻溫度（TjMax）", "value": tjmax, "unit": "°C", "temp": True,
                      "note": "到這個溫度 CPU 就會降頻保護自己（從 CPU 讀的）；HWGlance 的門檻照它算"})
    for i, s in enumerate(p.many("Temperature", r"CCD.*")):
        temps.append(_temp(s, f"{label('Temperature', s.name)}（瞬間）", limits,
                           None if i else "CPU 晶片當下的溫度，每秒會跳 20～30°C，是正常的；看 CPU 溫度就好", like=head))
    temps += [_temp(s, None, limits) for s in p.many("Temperature")]
    threads = p.many("Load", r"CPU Core #\d+(?: Thread #\d+)?")
    loads = [_reading(p.one("Load", "CPU Total"), "總負載"),
             _reading(p.one("Load", "CPU Core Max"), "最忙的執行緒",
                      f"{len(threads)} 個執行緒裡最忙的那一個" if threads else None)]
    bars = {"label": "各執行緒", "unit": "%", "max": 100, "dense": True,
            "items": [{"label": "#" + "-".join(re.findall(r"#(\d+)", s.name)), "value": _round(s.value, 0)} for s in threads]}
    clocks = [_reading(p.one("Clock", "Cores (Average)"), "平均時脈"),
              _reading(p.one("Clock", "Cores (Average Effective)"), "平均實際時脈", "扣掉核心休息的時間，比較接近實際在跑的速度"),
              _reading(p.one("Clock", "Bus Speed"), "匯流排")]
    power = [_reading(p.one("Power", "Package", "CPU Package"), "整顆 CPU 功耗"),
             _reading(p.one("Power", "CPU Cores"), "核心功耗", "只算 CPU 核心，不含內顯與其他部分"),       # Intel
             _reading(p.one("Voltage", "Core (SVI2 TFN)", "CPU Core"), "核心電壓", "CPU 回報給主機板供電的核心電壓"),
             _reading(p.one("Voltage", "SoC (SVI2 TFN)"), "SoC 電壓", "記憶體控制器、I/O 那一塊的電壓")]
    return [_section("規格", spec, facts=True), _section("溫度", temps, measure="temp"),
            _section("負載", loads, measure="load", bars=bars if threads else None),
            _section("時脈", clocks, measure="clock"), _section("每個核心", table=cores),
            _section("功耗與電壓", power, measure="power"), _others(p, limits)]


def _vram_summary(procs: list[dict], listed: list[dict], used: float | None) -> list[dict] | None:
    """排行下面的合計：列出的＋沒列的小程式＋沒算到程式頭上的＝整張卡的「已用」（SPEC D40）。
    好幾個程式共用的畫面會重複算，加起來可能比「已用」多：這時不硬湊，回傳 None 就不列。"""
    if not used:
        return None
    small = [x["bytes"] for x in procs if 0 < x["bytes"] < PROCESS_MIN_BYTES]
    top = sum(x["bytes"] for x in listed)
    rest = used - top - sum(small)
    if rest < 0:
        return None

    def row(title: str, n: float, note: str | None = None) -> dict:
        value, unit = _bytes(n)
        return {"label": title, "value": value, "unit": unit, **({"note": note} if note else {})}

    return [row(f"上面 {len(listed)} 個程式", top),
            *([row(f"其他 {len(small)} 個程式", sum(small), "每個都不到 100 MB")] if small else []),
            row("沒有算到程式頭上的", rest, "整張卡用掉、但 Windows 沒有說是哪個程式的，可能是驅動程式或系統留著的"),
            row("合計（整張卡已用）", used)]


def _gpu(dev: dict, parts: list[RawHardware], tree: list[RawHardware], specs: dict,
         limits: Limits) -> list[dict | None]:
    hw = parts[0]
    p = _Picker(parts)
    info = (specs.get("gpus") or {}).get(hw.name) or {}
    total = p.one("SmallData", "GPU Memory Total")
    released = f'{info["driverDate"]} 發行' if info.get("driverDate") else None
    spec = [_model(dev, hw.name),
            _row("顯存容量", round(total.value / 1024), "GB") if total is not None and total.value else None,
            _row("驅動版本", info["driver"], info=released) if info.get("driver") else None]
    temps = [_temp(p.one("Temperature", "GPU Core"), "核心", limits, "顯示卡晶片的溫度"),
             _temp(p.one("Temperature", "GPU Hot Spot"), "熱點", limits, "晶片上最熱的一點，比核心高 10～15°C 是正常的"),
             _temp(p.one("Temperature", "GPU Memory Junction"), "顯存", limits, "顯存晶片最熱的地方，比核心高 10～20°C 是正常的")]
    temps += [_temp(s, None, limits) for s in p.many("Temperature")]
    engines = []
    for title, pattern in GPU_ENGINES:
        values = [s.value for s in p.many("Load", pattern) if s.value is not None]
        if values:
            engines.append({"label": title, "value": _round(max(values), 0)})
    p.many("Load", r"D3D .*")                           # 其他 D3D 引擎（VR、JPEG…）幾乎都是 0，不列
    loads = [_reading(p.one("Load", "GPU Core"), "核心負載")]
    bars = {"label": "各部分", "unit": "%", "max": 100, "items": engines}
    clocks = [_reading(p.one("Clock", "GPU Core"), "核心時脈"), _reading(p.one("Clock", "GPU Memory"), "顯存時脈")]
    capacity = total.value if total is not None and total.value else None      # 顯存容量（MB）
    used = possible(p.one("SmallData", "GPU Memory Used"), capacity)
    d3d_used = possible(p.one("SmallData", "D3D Dedicated Memory Used"), capacity)     # 整張卡的，不是各程式加總
    vram = [_reading(used, "已用"),
            _reading(possible(p.one("SmallData", "GPU Memory Free"), capacity), "可用"),
            _reading(possible(p.one("Load", "GPU Memory"), 100), "使用率"),
            _reading(d3d_used, "Windows 統計的已用", "Windows 數的整張卡用量")
            if used is None or used.value is None else None,                    # 讀得到「已用」就不重複列
            _reading(p.one("SmallData", "D3D Shared Memory Used"), "借用的系統記憶體", "顯存不夠時借用系統記憶體的量")]
    power = [_reading(p.one("Power", "GPU Package", "GPU Power"), "功耗"),
             _reading(p.one("Load", "GPU Power"), "功耗佔額定", "目前功耗是額定功耗的幾 %，瞬間超過 100% 是正常的"),
             _reading(p.one("Load", "GPU Board Power"), "整卡功耗佔額定"),
             _reading(p.one("Voltage", "GPU Core Voltage", "GPU Core"), "核心電壓")]
    users = None
    if specs.get("gpuProcesses") is not None:              # 只有服務查得到時才有（device_details 的 procs）
        big = [x for x in specs["gpuProcesses"] if x["bytes"] >= PROCESS_MIN_BYTES]
        if capacity:                                       # 比整張卡還多的不是實際佔用（別張卡上的、計數器出錯）
            big = [x for x in big if x["bytes"] <= capacity * VRAM_SLACK * 2**20]
        whole = capacity * 2**20 if capacity else max((x["bytes"] for x in big), default=0)
        items = [{"label": x["name"], "note": f'PID {x["pid"]}', **dict(zip(("value", "unit"), _bytes(x["bytes"]))),
                  "share": round(min(1.0, x["bytes"] / whole), 3),
                  # 「關閉」按鈕用（processes.py）：pid＋啟動時間才認得出同一個程式；查不到啟動時間、系統程式不給關
                  **({"process": {"pid": x["pid"], "created": x["created"]}}
                     if x.get("created") and not x.get("protected") else {})}
                 for x in big]
        ranking = None
        if items:   # 跟讀數長得不一樣：名次＋佔總顯存的長條（使用者 2026-11-01 說會跟其他讀數混在一起）
            ranking = {"items": items}
            if capacity:
                value, unit = _bytes(whole)
                ranking["total"] = {"value": value, "unit": unit}
            card = used or d3d_used
            summary = _vram_summary(specs["gpuProcesses"], big, card.value * 2**20 if card and card.value else None)
            if summary:
                ranking["summary"] = summary
        note = ("Windows 統計各程式實際放在顯存裡的量，只列超過 100 MB 的；工作管理員的數字連沒放在顯存裡的也算，"
                "會比這裡大。系統程式沒有「關閉」")
        users = _section("顯存被誰佔用", (), note, info=None if items else "目前沒有程式超過 100 MB", measure="data",
                         ranking=ranking, keep=True)
    fans = _fan_table(p)
    stopped = fans is not None and all(r["cells"][0] in (NOT_CONNECTED, STOPPED) for r in fans["rows"])
    pcie = [_reading(p.one("Throughput", "GPU PCIe Rx"), "接收"), _reading(p.one("Throughput", "GPU PCIe Tx"), "傳送")]
    return [_section("規格", spec, facts=True), _section("溫度", temps, measure="temp"),
            _section("負載", loads, "3D 是遊戲與繪圖，複製是搬資料，影片編碼／解碼是錄影與播放", measure="load",
                     bars=bars if engines else None),
            _section("時脈", clocks, measure="clock"), _section("顯存", vram, measure="data"), users,
            _section("功耗與電壓", power, measure="power"),
            _section("風扇", info="溫度低時風扇會停轉，是正常的" if stopped else None, measure="fan", table=fans),
            _section("PCIe 傳輸", pcie, PCIE_NOTE_NVIDIA if hw.type == "GpuNvidia" else PCIE_NOTE, measure="flow"), _others(p, limits)]


def _board(dev: dict, parts: list[RawHardware], tree: list[RawHardware], specs: dict,
           limits: Limits) -> list[dict | None]:
    hw = parts[0]
    p = _Picker(parts)
    board, bios = specs.get("board") or {}, specs.get("bios") or {}
    chips = [part.name for part in hw.walk() if part is not hw]
    spec = [_model(dev, board.get("product") or hw.name),
            _row("廠商", board["maker"]) if board.get("maker") else None,
            _row("版本", board["version"]) if board.get("version") else None,
            _row("BIOS 版本", bios["version"]) if bios.get("version") else None,
            _row("BIOS 日期", bios["date"]) if bios.get("date") else None,
            _row("感測晶片", "、".join(chips), note="主機板上量溫度、電壓、風扇的晶片") if chips else None]
    temps = []
    for s in p.many("Temperature"):
        title, note = BOARD_TEMPS.get(s.name, (None, None))
        temps.append(_temp(s, title, limits, note))
    volts = []
    for s in p.many("Voltage"):
        title, note = VOLTAGES.get(s.name, (None, None))
        volts.append(_reading(s, title, note))
    return [_section("規格", spec, facts=True), _section("溫度", temps, measure="temp"),
            _section("風扇", measure="fan", table=_fan_table(p)),
            _section("電壓", volts, "+12V、+5V、+3.3V 在 ±5% 內都算正常", measure="power"), _others(p, limits)]


def _memory(dev: dict, parts: list[RawHardware], tree: list[RawHardware], specs: dict,
            limits: Limits) -> list[dict | None]:
    ram = next((hw for hw in parts if hw.id == "/ram" or hw.name == "Total Memory"), None)
    virtual = next((hw for hw in parts if hw.id == "/vram" or hw.name == "Virtual Memory"), None)
    dimms = [hw for hw in parts if hw is not ram and hw is not virtual]
    pr, pv = _Picker([ram] if ram else []), _Picker([virtual] if virtual else [])
    temps = [_temp(s, None, limits) for hw in dimms for s in hw.sensors if s.type == "Temperature"]
    used, free = pr.one("Data", "Memory Used"), pr.one("Data", "Memory Available")
    total = used.value + free.value if used and free and used.value is not None and free.value is not None else None
    slots = specs.get("memory") or []
    filled = [m for m in slots if m.get("sizeMB")]
    kinds = sorted({m["type"] for m in filled if m.get("type")})
    installed = round(sum(m["sizeMB"] for m in filled) / 1024) if filled else None
    spec = [_row("總容量", installed, "GB") if installed else None,
            _row("Windows 可用" if installed else "總容量", round(total, 1), "GB",
                 "比插的少一點是正常的，有一小塊保留給硬體" if installed else None) if total else None,
            _row("種類", "、".join(kinds)) if kinds else None,
            _row("插了幾條", f"{len(filled)} 條（共 {len(slots)} 個插槽）") if slots else None,
            None if temps else _row("溫度感測器", "沒有", note="DDR4 大多沒有溫度感測器")]
    table = None
    if slots:
        table = {"columns": [{"label": "廠牌"}, {"label": "型號"}, {"label": "容量", "unit": "GB"},
                             {"label": "速度", "unit": "MT/s"}, {"label": "電壓", "unit": "V"}],
                 "rows": [{"label": m.get("slot") or f"插槽 {i + 1}",
                           "cells": [m.get("maker"), m.get("part"), round(m["sizeMB"] / 1024), m.get("speed"),
                                     round(m["voltageMV"] / 1000, 2) if m.get("voltageMV") else None]
                           if m.get("sizeMB") else ["（空）", None, None, None, None]}
                          for i, m in enumerate(slots)]}
    return [_section("規格", spec, facts=True),
            _section("實體記憶體", [_reading(used, "已用"), _reading(free, "可用"), _reading(pr.one("Load", "Memory"), "使用率")],
                     measure="data"),
            _section("虛擬記憶體", [_reading(pv.one("Data", "Memory Used"), "已用"),
                                   _reading(pv.one("Data", "Memory Available"), "可用"),
                                   _reading(pv.one("Load", "Memory"), "使用率")],
                     "實體記憶體加上分頁檔（硬碟上的延伸空間）", measure="data"),
            _section("溫度", temps, measure="temp"), _section("插槽", table=table)]


def _storage(dev: dict, parts: list[RawHardware], tree: list[RawHardware], specs: dict,
             limits: Limits) -> list[dict | None]:
    hw = parts[0]
    p = _Picker(parts)
    disks = specs.get("disks") or {}
    disk = disks.get(hw.id.rstrip("/").rsplit("/", 1)[-1]) or next(
        (d for d in disks.values() if d.get("model") == hw.name), {})
    total = p.one("Data", "Total Space")
    media = MEDIA_NAMES.get(dev.get("media"), "硬碟")
    spec = [_model(dev, hw.name), _row("類型", media),
            _row("介面", disk["bus"]) if disk.get("bus") and disk["bus"] not in media else None,     # 「NVMe SSD」已經說了
            _row("容量", *_scaled(total)) if total is not None and total.value else None,
            _row("韌體版本", disk["firmware"]) if disk.get("firmware") else None,
            _row("轉速", disk["rpm"], "RPM") if disk.get("rpm") else None]
    floor = p.one("Level", "Available Spare Threshold")
    hours = p.one("Factor", "Power On Hours")
    life, worn = p.one("Level", "Life"), p.one("Level", "Percentage Used")
    health = [_row("Windows 判斷", HEALTH_NAMES.get(disk["health"], disk["health"])) if disk.get("health") else None,
              _reading(life, "剩餘壽命", "SSD 的寫入壽命，100% 是全新"),
              _reading(worn, "已用壽命", "廠商保證的寫入量用掉多少") if life is None else None,      # 跟剩餘壽命加起來是 100
              _reading(p.one("Level", "Available Spare"), "備用空間", "SSD 留著替換壞掉區塊的空間",
                       f"低於 {floor.value:g}% 要注意" if floor is not None and floor.value else None),
              _reading(p.one("Data", "Data Written"), "總寫入量"), _reading(p.one("Data", "Data Read"), "總讀取量"),
              _reading(p.one("Factor", "Power On Count"), "通電次數"),
              _row("通電時數", _round(hours.value, 0), "小時", info=f"約 {hours.value / 24:,.0f} 天")
              if hours is not None and hours.value is not None else None]
    temps = [_temp(p.one("Temperature", *STORAGE_HEADLINE), "目前溫度", limits)]
    temps += [_temp(s, None, limits) for s in p.many("Temperature", r"Temperature #\d+")]
    temps += [_limit(p.one("Temperature", "Warning Temperature"), "警告溫度", "超過這個溫度，硬碟會降速保護自己"),
              _limit(p.one("Temperature", "Critical Temperature"), "危險溫度", "超過這個溫度，硬碟可能自動關機")]
    space = [_reading(p.one("Load", "Used Space"), "已用"), _reading(p.one("Data", "Free Space"), "可用")]
    activity = [_reading(p.one("Throughput", "Read Rate"), "讀取速度"), _reading(p.one("Throughput", "Write Rate"), "寫入速度"),
                _reading(p.one("Load", "Total Activity"), "忙碌", "有多少時間在讀寫"),
                _reading(p.one("Load", "Read Activity"), "讀取忙碌"), _reading(p.one("Load", "Write Activity"), "寫入忙碌")]
    return [_section("規格", spec, facts=True), _section("健康", health), _section("溫度", temps, "硬碟每 10 秒讀一次", measure="temp"),
            _section("空間", space, measure="data"), _section("讀寫", activity, DISK_BUSY_NOTE, measure="flow"), _others(p, limits)]


def _generic(dev: dict, parts: list[RawHardware], tree: list[RawHardware], specs: dict,
             limits: Limits) -> list[dict | None]:
    p = _Picker(parts)
    return [_section("溫度", [_temp(s, None, limits) for s in p.many("Temperature")], measure="temp"),
            _section("風扇", measure="fan", table=_fan_table(p)), _others(p, limits)]


BUILDERS: dict[str, Callable[..., list[dict | None]]] = {
    "cpu": _cpu, "gpu": _gpu, "board": _board, "memory": _memory, "storage": _storage}


def device_details(tree: list[RawHardware], snapshot: dict, device_id: str, specs: dict | None = None,
                   procs: list[dict] | None = None) -> dict | None:
    """device_id 是快照 devices 的 id（記憶體是 /ram，代表所有記憶體硬體）。找不到回傳 None。
    procs：佔用顯存的程式 [{pid, name, bytes}]（顯示卡才用得到；None 表示查不到，不列那一段）。"""
    if procs is not None:
        specs = {**(specs or {}), "gpuProcesses": procs}
    dev = next((d for d in snapshot.get("devices", []) if d["id"] == device_id), None)
    if dev is None:
        return None
    if dev["kind"] == "memory":
        parts = [hw for hw in tree if hw.type == "Memory"]
    else:
        parts = [hw for hw in tree if hw.id == device_id]
    if not parts:
        return None
    limits: Limits = {t["id"]: t for d in snapshot["devices"] for t in d["temps"]}
    sections = BUILDERS.get(dev["kind"], _generic)(dev, parts, tree, specs or {}, limits)
    return {"id": dev["id"], "kind": dev["kind"], "name": dev["name"], "sub": dev["sub"],
            "sections": [s for s in sections if s]}
