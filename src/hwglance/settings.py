"""使用者設定：data/settings.json。門檻只存跟預設不一樣的；檔案壞掉或值不認得就用預設，不會讓程式開不起來。

    unit         溫度單位 C／F（只影響顯示，門檻一律以 °C 存）
    interval     幾秒讀一次：1、2、5
    closeToTray  關掉視窗時留在系統匣繼續監控（False＝整個結束）
    bands        {種類: [偏高, 過熱]}，°C
    colors       {硬體種類: 調色盤的名稱或 #rrggbb}，卡片的顏色（圖示、色條、儀表、走勢）；只存改過的
    mini         迷你模式：items 要顯示的項目、order 分組順序、opacity 背景不透明度 %、scale 大小 %、
                 locked 鎖定（滑鼠穿透）；跟預設一樣就不存
    trayHintShown、miniLockHintShown  「還在系統匣」「迷你模式已鎖定」的通知跳過了沒（都只跳一次）
"""
from __future__ import annotations

import json
import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import paths
from .mini.items import DEFAULT_ITEMS, DEFAULT_ORDER, GROUP_IDS, ITEM_IDS
from .sensors.thresholds import DEFAULTS, Band

UNITS = ("C", "F")
INTERVALS = (1, 2, 5)
BAND_RANGE = (20.0, 130.0)
COLOR_PRESETS = ("blue", "indigo", "purple", "pink", "teal", "sky", "lime", "silver")   # tokens.css 的 --swatch-*
# 主機板、網路用中性的灰：再多一兩個顏色，就會跟別的種類或綠黃紅的警示色分不開（SPEC D42）
COLOR_DEFAULTS = {"cpu": "blue", "gpu": "purple", "board": "silver", "memory": "pink", "storage": "sky",
                  "network": "silver"}
COLOR_LABELS = {"cpu": "CPU", "gpu": "顯示卡", "board": "主機板", "memory": "記憶體", "storage": "硬碟",
                "network": "網路"}
HEX_COLOR = re.compile(r"#[0-9a-f]{6}\Z")
MINI_OPACITY = (0, 100)
MINI_SCALE = (70, 200)


@dataclass(frozen=True)
class MiniSettings:
    items: tuple[str, ...] = DEFAULT_ITEMS
    order: tuple[str, ...] = DEFAULT_ORDER
    opacity: int = 55                    # 背景不透明度（%）；字永遠不透明
    scale: int = 100                     # 大小（%）
    locked: bool = False                 # 鎖定：滑鼠穿透，玩遊戲時點不到它


def mini_json(m: MiniSettings) -> dict:
    return {"items": list(m.items), "order": list(m.order), "opacity": m.opacity, "scale": m.scale,
            "locked": m.locked}


def mini_from(data: object, *, strict: bool = False) -> MiniSettings:
    """設定檔讀進來時寬鬆（不認得的丟掉、超出範圍的拉回來）；API 存檔時 strict，不合理就丟 ValueError。"""
    def bad(message: str) -> None:
        if strict:
            raise ValueError(message)

    base = MiniSettings()
    if not isinstance(data, dict):
        bad("迷你模式的設定格式不對")
        return base
    items: list[str] = []
    raw = data.get("items", list(base.items))
    for i in raw if isinstance(raw, list) else []:
        if i not in ITEM_IDS:
            bad(f"迷你模式不認得的項目：{i}")
        elif i not in items:
            items.append(i)
    order: list[str] = []
    raw = data.get("order", list(base.order))
    for g in raw if isinstance(raw, list) else []:
        if g not in GROUP_IDS:
            bad(f"迷你模式不認得的分組：{g}")
        elif g not in order:
            order.append(g)
    order += [g for g in DEFAULT_ORDER if g not in order]     # 新加的分組排到最後

    def number(key: str, lo: int, hi: int, default: int, name: str) -> int:
        value = data.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            bad(f"迷你模式的{name}要是數字")
            return default
        if not lo <= value <= hi:
            bad(f"迷你模式的{name}要在 {lo}～{hi}% 之間")
        return round(min(hi, max(lo, value)))

    locked = data.get("locked", base.locked)
    if not isinstance(locked, bool):
        bad("迷你模式的鎖定要是 true／false")
        locked = base.locked
    return MiniSettings(tuple(items), tuple(order), number("opacity", *MINI_OPACITY, base.opacity, "背景不透明度"),
                        number("scale", *MINI_SCALE, base.scale, "大小"), locked)


@dataclass(frozen=True)
class DiskIoSettings:
    notify: bool = True
    diskWarnGB: float = 4
    diskHotGB: float = 20
    procWarnGB: float = 1
    procHotGB: float = 10
    tbw: dict[str, float] = field(default_factory=dict)
    ignore: tuple[str, ...] = ()


def diskio_json(settings: DiskIoSettings, *, changes_only: bool = False) -> dict:
    base = DiskIoSettings()
    values = vars(settings)
    out = {key: value for key, value in values.items()
           if not changes_only or value != getattr(base, key)}
    if "ignore" in out:
        out["ignore"] = list(out["ignore"])
    return out


def diskio_from(data: object, *, strict: bool = False) -> DiskIoSettings:
    def bad(label: str) -> None:
        if strict:
            raise ValueError(f"硬碟讀寫設定不合理：{label}")

    def valid(value: object, low: float, high: float) -> bool:
        return type(value) in (int, float) and low <= value <= high

    base = DiskIoSettings()
    if not isinstance(data, dict):
        bad("設定格式")
        return base
    out = {}
    notify = data.get("notify", base.notify)
    if isinstance(notify, bool):
        out["notify"] = notify
    else:
        bad("通知開關")
    for prefix, low in (("disk", 0.5), ("proc", 0.1)):
        warn, hot = prefix + "WarnGB", prefix + "HotGB"
        for key in (warn, hot):
            default = getattr(base, key)
            value = data.get(key, default)
            if not valid(value, low, 1000):
                bad(f"{key} 須在 {low:g}～1000 GB")
                value = default
            out[key] = value
        if out[hot] < out[warn]:
            bad("警告門檻須大於或等於注意門檻")
            out[warn], out[hot] = getattr(base, warn), getattr(base, hot)
    tbw = data.get("tbw", {})
    if not isinstance(tbw, dict):
        bad("TBW 格式")
        tbw = {}
    out["tbw"] = {}
    for key, value in tbw.items():
        if isinstance(key, str) and key and valid(value, 10, 100000):
            out["tbw"][key] = value
        else:
            bad("TBW 須在 10～100000 TB")
    ignore = data.get("ignore", [])
    if not isinstance(ignore, list):
        bad("不提醒清單格式")
        ignore = []
    names = {}
    for name in ignore:
        if isinstance(name, str) and 0 < len(name.strip().lower()) <= 260 and not set(name) & set("/\\\x00"):
            names[name.strip().lower()] = None
        else:
            bad("不提醒清單須填執行檔名，每個最多 260 字")
    if len(names) > 100:
        bad("不提醒清單最多 100 個程式")
    out["ignore"] = tuple(list(names)[:100])
    return DiskIoSettings(**out)


@dataclass(frozen=True)
class Settings:
    unit: str = "C"
    interval: int = 1
    close_to_tray: bool = True
    bands: dict[str, tuple[float, float]] = field(default_factory=dict)   # 只放改過的
    tray_hint_shown: bool = False                                        # 「還在系統匣」的提示顯示過了沒
    mini_lock_hint_shown: bool = False                                   # 「迷你模式已鎖定」的提示顯示過了沒
    colors: dict[str, str] = field(default_factory=dict)                 # 只放改過的
    mini: MiniSettings = field(default_factory=MiniSettings)
    diskio: DiskIoSettings = field(default_factory=DiskIoSettings)

    def merged_bands(self) -> dict[str, Band]:
        out = dict(DEFAULTS)
        for kind, (warm, hot) in self.bands.items():
            if kind in out:
                out[kind] = Band(warm, hot)
        return out


def valid_band(warm: float, hot: float) -> bool:
    return BAND_RANGE[0] <= warm < hot <= BAND_RANGE[1]


def only_changes(bands: dict[str, tuple[float, float]]) -> dict[str, tuple[float, float]]:
    """跟預設一樣的門檻不存：之後調整預設時，沒改過的人會跟著新預設走。"""
    out = {}
    for kind, (warm, hot) in bands.items():
        default = DEFAULTS.get(kind)
        if default is not None and (warm, hot) != (default.warm, default.hot):
            out[kind] = (float(warm), float(hot))
    return out


def valid_color(value: object) -> bool:
    return isinstance(value, str) and (value in COLOR_PRESETS or HEX_COLOR.match(value) is not None)


def color_changes(colors: dict) -> dict[str, str]:
    """跟預設一樣的顏色不存（同 only_changes）；自訂色一律小寫；不認得的丟掉。"""
    out = {}
    for kind, value in colors.items():
        value = value.lower() if isinstance(value, str) else value
        if kind in COLOR_DEFAULTS and valid_color(value) and value != COLOR_DEFAULTS[kind]:
            out[kind] = value
    return out


def parse(data: object) -> Settings:
    s = Settings()
    if not isinstance(data, dict):
        return s
    unit = data.get("unit") if data.get("unit") in UNITS else s.unit
    interval = data.get("interval") if data.get("interval") in INTERVALS else s.interval
    close = data.get("closeToTray") if isinstance(data.get("closeToTray"), bool) else s.close_to_tray
    hint = data.get("trayHintShown") if isinstance(data.get("trayHintShown"), bool) else False
    lock_hint = data.get("miniLockHintShown") if isinstance(data.get("miniLockHintShown"), bool) else False
    bands: dict[str, tuple[float, float]] = {}
    raw = data.get("bands")
    if isinstance(raw, dict):
        for kind, pair in raw.items():
            try:
                warm, hot = (float(x) for x in pair)
            except (TypeError, ValueError):
                continue
            if kind in DEFAULTS and valid_band(warm, hot):
                bands[kind] = (warm, hot)
    colors = color_changes(data["colors"]) if isinstance(data.get("colors"), dict) else {}
    mini = mini_from(data["mini"]) if "mini" in data else MiniSettings()
    return Settings(unit=unit, interval=interval, close_to_tray=close, bands=only_changes(bands),
                    tray_hint_shown=hint, mini_lock_hint_shown=lock_hint, colors=colors, mini=mini,
                    diskio=diskio_from(data.get("diskio", {})))


def to_json(s: Settings) -> dict:
    out = {"unit": s.unit, "interval": s.interval, "closeToTray": s.close_to_tray,
           "bands": {k: list(v) for k, v in s.bands.items()}, "trayHintShown": s.tray_hint_shown,
           "miniLockHintShown": s.mini_lock_hint_shown,
           "colors": dict(s.colors)}
    if s.mini != MiniSettings():                          # 跟預設一樣就不存：之後改預設，沒動過的人會跟著變
        out["mini"] = mini_json(s.mini)
    if diskio := diskio_json(s.diskio, changes_only=True):
        out["diskio"] = diskio
    return out


class SettingsStore:
    """設定的唯一來源：API 改、本體讀。改了會通知訂閱者（例如感測服務換門檻、換更新頻率）。"""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or paths.settings_file()
        self._lock = threading.Lock()
        self._listeners: list[Callable[[Settings], None]] = []
        try:
            self._settings = parse(json.loads(self._path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            self._settings = Settings()

    def get(self) -> Settings:
        with self._lock:
            return self._settings

    def subscribe(self, listener: Callable[[Settings], None]) -> None:
        self._listeners.append(listener)

    def update(self, **changes) -> Settings:
        """changes 用 Settings 的欄位名；bands 會先去掉跟預設一樣的。值不合法丟 ValueError。"""
        if "bands" in changes:
            for kind, (warm, hot) in changes["bands"].items():
                if kind not in DEFAULTS:
                    raise ValueError(f"不認得的種類：{kind}")
                if not valid_band(warm, hot):
                    raise ValueError(f"{kind} 的門檻不合理：偏高要小於過熱，而且在 "
                                     f"{BAND_RANGE[0]:.0f}～{BAND_RANGE[1]:.0f}°C 之間")
            changes["bands"] = only_changes(changes["bands"])
        if "colors" in changes:
            for kind, value in changes["colors"].items():
                if kind not in COLOR_DEFAULTS:
                    raise ValueError(f"不認得的種類：{kind}")
                if not valid_color(value.lower() if isinstance(value, str) else value):
                    raise ValueError(f"{COLOR_LABELS[kind]} 的顏色不認得：{value}（要調色盤裡的顏色或 #rrggbb）")
            changes["colors"] = color_changes(changes["colors"])
        if "mini" in changes and not isinstance(changes["mini"], MiniSettings):
            changes["mini"] = mini_from(changes["mini"], strict=True)
        if "diskio" in changes and not isinstance(changes["diskio"], DiskIoSettings):
            changes["diskio"] = diskio_from(changes["diskio"], strict=True)
        if "unit" in changes and changes["unit"] not in UNITS:
            raise ValueError(f"溫度單位只能是 {'、'.join(UNITS)}")
        if "interval" in changes and changes["interval"] not in INTERVALS:
            raise ValueError(f"更新頻率只能是 {'、'.join(map(str, INTERVALS))} 秒")
        with self._lock:
            self._settings = replace(self._settings, **changes)
            current = self._settings
            self._save(current)
        for listener in self._listeners:
            listener(current)
        return current

    def _save(self, s: Settings) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(to_json(s), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self._path)
