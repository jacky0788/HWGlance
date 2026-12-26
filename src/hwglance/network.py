"""網路速度（SPEC D41）：網路卡現在每秒收、送多少。只讀 Windows 的累計計數，不連任何伺服器、不是測速。

`read_adapters`：GetIfTable2（免管理員）→ 連著線的實體網路卡。只算實體的：VPN、虛擬交換器的流量最後也會
經過實體網路卡，一起算會重複。數字包含區域網路（例如從 NAS 複製檔案）。
`NetworkMeter.read()`：兩次讀數相減除以時間。感測執行緒每輪呼叫一次，結果放進快照的 `network`：
    {down, up（位元組/秒，還不知道是 None）, peakDown, peakUp, totalDown, totalUp（HWGlance 開啟以來）, adapters}
`DemoNetwork`：示範資料用，數字是算出來的，不讀這台的網路卡。
"""
from __future__ import annotations

import ctypes
import math
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass

MAX_GAP = 15.0                          # 兩次讀數隔太久（睡眠醒來）：平均沒有意義，那一輪不算速度
IF_TYPE_WIFI = 71
OPER_UP = 1
HARDWARE, FILTER = 0x01, 0x02           # InterfaceAndOperStatusFlags：實體網路卡、掛在上面的篩選層（計數會重複）


@dataclass(frozen=True)
class Adapter:
    key: int                            # Windows 的介面 LUID
    name: str                           # 乙太網路、Wi-Fi…
    model: str
    wifi: bool
    link: int | None                    # 連線速度（位元/秒）
    received: int                       # 累計位元組
    sent: int


class _IfRow2(ctypes.Structure):        # MIB_IF_ROW2（netioapi.h），64 位元是 1352 位元組
    _fields_ = [
        ("luid", ctypes.c_uint64), ("index", ctypes.c_uint32), ("guid", ctypes.c_uint32 * 4),
        ("alias", ctypes.c_uint16 * 257), ("description", ctypes.c_uint16 * 257),
        ("physLen", ctypes.c_uint32), ("phys", ctypes.c_uint8 * 32), ("permPhys", ctypes.c_uint8 * 32),
        ("mtu", ctypes.c_uint32), ("type", ctypes.c_uint32), ("tunnel", ctypes.c_uint32),
        ("media", ctypes.c_uint32), ("physMedium", ctypes.c_uint32), ("access", ctypes.c_uint32),
        ("direction", ctypes.c_uint32), ("flags", ctypes.c_uint8), ("oper", ctypes.c_uint32),
        ("admin", ctypes.c_uint32), ("connect", ctypes.c_uint32), ("networkGuid", ctypes.c_uint32 * 4),
        ("connection", ctypes.c_uint32), ("txSpeed", ctypes.c_uint64), ("rxSpeed", ctypes.c_uint64),
        ("inOctets", ctypes.c_uint64), ("inOther", ctypes.c_uint64 * 8),
        ("outOctets", ctypes.c_uint64), ("outOther", ctypes.c_uint64 * 8),
    ]


class _IfTable2(ctypes.Structure):
    _fields_ = [("count", ctypes.c_uint32), ("rows", _IfRow2 * 1)]


def _text(raw) -> str:
    return bytes(raw).decode("utf-16-le", "replace").split("\0", 1)[0]


def adapter_from(row: _IfRow2) -> Adapter | None:
    """連著線的實體網路卡才要，其他回傳 None。"""
    if row.oper != OPER_UP or not row.flags & HARDWARE or row.flags & FILTER:
        return None
    link = row.rxSpeed if 0 < row.rxSpeed < 2 ** 63 else None      # 不知道時 Windows 填全 1
    return Adapter(row.luid, _text(row.alias), _text(row.description), row.type == IF_TYPE_WIFI, link,
                   row.inOctets, row.outOctets)


def read_adapters() -> list[Adapter]:
    if sys.platform != "win32":
        return []
    api = ctypes.WinDLL("iphlpapi")
    api.FreeMibTable.argtypes = (ctypes.c_void_p,)
    api.FreeMibTable.restype = None
    table = ctypes.POINTER(_IfTable2)()
    if error := api.GetIfTable2(ctypes.byref(table)):
        raise OSError(f"GetIfTable2 失敗（{error}）")
    try:
        first = ctypes.addressof(table.contents) + _IfTable2.rows.offset
        rows = (_IfRow2 * table.contents.count).from_address(first)
        return [a for row in rows if (a := adapter_from(row)) is not None]
    finally:
        api.FreeMibTable(table)


class NetworkMeter:
    def __init__(self, reader: Callable[[], list[Adapter]] = read_adapters,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._reader, self._clock = reader, clock
        self._last: dict[int, Adapter] = {}
        self._at: float | None = None
        self._total = [0, 0]
        self._peak: list[float | None] = [None, None]

    def read(self) -> dict:
        adapters, now = self._reader(), self._clock()
        seconds = now - self._at if self._at is not None else 0.0
        shown, speeds = [], []
        for a in adapters:
            before = self._last.get(a.key)
            rate = None
            # 計數變小＝網路卡重新啟動過，這一輪當成第一次看到
            if before is not None and a.received >= before.received and a.sent >= before.sent:
                delta = (a.received - before.received, a.sent - before.sent)
                self._total[0] += delta[0]
                self._total[1] += delta[1]
                if 0 < seconds <= MAX_GAP:
                    rate = (delta[0] / seconds, delta[1] / seconds)
                    speeds.append(rate)
            shown.append({"name": a.name, "model": a.model, "wifi": a.wifi, "link": a.link,
                          "down": rate and round(rate[0]), "up": rate and round(rate[1])})
        self._last, self._at = {a.key: a for a in adapters}, now
        now_speed = [round(sum(s[i] for s in speeds)) if speeds else None for i in (0, 1)]
        for i, value in enumerate(now_speed):
            if value is not None:
                self._peak[i] = max(value, self._peak[i] or 0)
        return {"down": now_speed[0], "up": now_speed[1], "peakDown": self._peak[0], "peakUp": self._peak[1],
                "totalDown": self._total[0], "totalUp": self._total[1], "adapters": shown}


def network_history(status: dict | None) -> dict[str, float | None]:
    """折線圖要記的值；鍵跟前端 useHistory.ts 的 valuesOf 一樣。黑盒子不記網路速度。"""
    return {"network#down": status["down"], "network#up": status["up"]} if status else {}


class DemoNetwork(NetworkMeter):
    """示範：平常幾 Mbps，每 90 秒有一段 25 秒左右的下載。"""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._start = clock()
        self._count = [0.0, 0.0]
        self._demo_at = self._start
        super().__init__(self._adapters, clock)

    @staticmethod
    def speed(t: float) -> tuple[float, float]:
        wave = 1 + 0.5 * math.sin(t / 3) + 0.3 * math.sin(t * 1.7)
        busy = max(0.0, math.sin((t % 90 - 40) / 25 * math.pi)) if 40 <= t % 90 <= 65 else 0.0
        return 400_000 * wave + 38_000_000 * busy, 60_000 * wave + 900_000 * busy

    def _adapters(self) -> list[Adapter]:
        now = self._clock()
        down, up = self.speed(now - self._start)
        self._count[0] += down * (now - self._demo_at)
        self._count[1] += up * (now - self._demo_at)
        self._demo_at = now
        return [Adapter(1, "乙太網路", "Demo 2.5GbE Controller", False, 1_000_000_000,
                        int(self._count[0]), int(self._count[1]))]
