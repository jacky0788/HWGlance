"""讀錯的數值在這裡擋下來（SPEC D35）。service 每一輪讀完就過一次，所以畫面、走勢、黑盒子、迷你模式拿到的都是過濾後的值。

只擋查得出原因的，不是看到大數字就丟：
- AMD 的 SVI2 電壓：LHM 0.9.6 拿不到 PCI 匯流排的鎖時，暫存器變數留在 0，電壓算成 1.550 − 0（Amd17Cpu.cs）。
  2026-11-07 真機 60 秒 4 次、核心和 SoC 同時發生；SoC 平常 1.08 V，1.55 V 是不可能的讀數。很常發生，所以沿用上一筆，
  不然數字每十幾秒閃一次；連續太多次就當成讀不到，不能一直掛著舊數字。
- 顯示卡引擎負載（D3D 3D、D3D Copy…）：LHM 用兩次取樣的執行時間差÷時間差算，沒有防呆，真機看過 142% 與 −657877%。
  略超出是時間差的抖動（實際就是滿載或閒置）就收回 0～100，超出太多就當成讀不到。

GPU Power、GPU Board Power 不在這裡：那是佔額定功耗的 %，瞬間真的會超過 100%（真機 117.6%）。
PCIe 傳輸量也不在這裡：LHM 超過 4 GiB/s 溢位變小，看起來是正常數字，擋不到（details.py 的說明有寫）。
這裡只改現在的值：最低最高留著 LHM 的原樣，畫面上顯示最低最高的只有溫度，溫度另有 VALID_TEMP。
"""
from __future__ import annotations

from .model import RawHardware, RawSensor

SVI2_VOLTAGES = frozenset({"Core (SVI2 TFN)", "SoC (SVI2 TFN)"})
SVI2_UNREAD = 1.55                      # 暫存器是 0 時公式算出來的值
VOLT_EPSILON = 0.0005                   # LHM 的值是 float，1.55 存成 1.5499999…
HOLD_TICKS = 5                          # 讀錯時最多沿用上一筆幾輪
ENGINE_LOAD_PREFIX = "D3D "
LOAD_SLACK = 5.0                        # 引擎負載超出 0～100 多少以內算抖動


def engine_load(value: float | None) -> float | None:
    """引擎負載：抖動收回 0～100，超出太多就當成讀不到。"""
    if value is None or not -LOAD_SLACK <= value <= 100 + LOAD_SLACK:
        return None
    return min(100.0, max(0.0, value))


class Sanity:
    """記得每個電壓上一筆好的值，所以是物件；一個 SensorService 一個，只在感測執行緒裡用。"""

    def __init__(self) -> None:
        self._held: dict[str, tuple[float, int]] = {}       # 感測器 id → (上一筆好的值, 已經連續沿用幾輪)

    def clean(self, tree: list[RawHardware]) -> None:
        """直接改 tree 裡的值。"""
        for hw in tree:
            for part in hw.walk():
                for s in part.sensors:
                    if s.type == "Voltage" and s.name in SVI2_VOLTAGES:
                        s.value = self._voltage(s)
                    elif s.type == "Load" and s.name.startswith(ENGINE_LOAD_PREFIX):
                        s.value = engine_load(s.value)

    def _voltage(self, s: RawSensor) -> float | None:
        if s.value is None:                                 # 暫停讀取（guard.py）：本來就該顯示「—」
            return None
        if abs(s.value - SVI2_UNREAD) > VOLT_EPSILON:
            self._held[s.id] = (s.value, 0)
            return s.value
        good, held = self._held.get(s.id, (None, 0))
        if good is None or held >= HOLD_TICKS:
            return None
        self._held[s.id] = (good, held + 1)
        return good
