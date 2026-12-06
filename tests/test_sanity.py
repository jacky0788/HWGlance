"""讀錯的數值（SPEC D35）：用假的讀數測，不碰硬體。"""
from __future__ import annotations

import pytest

from hwglance.sensors.demo import DemoSource
from hwglance.sensors.details import device_details
from hwglance.sensors.model import RawHardware, RawSensor
from hwglance.sensors.normalize import normalize
from hwglance.sensors.sanity import HOLD_TICKS, Sanity
from hwglance.sensors.service import SensorService

ENV = {"admin": True, "pawnio": "2.2.0"}
CORE, SOC = "Core (SVI2 TFN)", "SoC (SVI2 TFN)"


def tree(*sensors: RawSensor) -> list[RawHardware]:
    return [RawHardware("/x", "x", "Cpu", list(sensors))]


def volt(value: float | None, name: str = CORE) -> RawSensor:
    return RawSensor(f"/x/voltage/{name}", name, "Voltage", value)


def load(value: float | None, name: str = "D3D 3D") -> RawSensor:
    return RawSensor(f"/x/load/{name}", name, "Load", value)


def cleaned(sanity: Sanity, sensor: RawSensor) -> float | None:
    sanity.clean(tree(sensor))
    return sensor.value


# LHM 拿不到 PCI 匯流排的鎖時，公式算出 1.550 − 0（2026-11-07 真機 60 秒 4 次）；float 存的是 1.5499999523…
@pytest.mark.parametrize("glitch", [1.55, 1.5499999523162842])
def test_svi2_glitch_keeps_the_last_good_voltage(glitch):
    s = Sanity()
    assert cleaned(s, volt(1.081)) == 1.081
    assert cleaned(s, volt(glitch)) == 1.081
    assert cleaned(s, volt(1.075)) == 1.075


def test_svi2_core_and_soc_are_held_separately():
    s = Sanity()
    core, soc = volt(1.4, CORE), volt(1.08, SOC)
    s.clean(tree(core, soc))
    core, soc = volt(1.55, CORE), volt(1.55, SOC)
    s.clean(tree(core, soc))
    assert (core.value, soc.value) == (1.4, 1.08)


def test_svi2_glitch_with_nothing_to_hold_is_unreadable():
    assert cleaned(Sanity(), volt(1.55)) is None


def test_svi2_stops_holding_when_it_never_recovers():
    """一直讀不到就不能永遠掛著舊數字。"""
    s = Sanity()
    cleaned(s, volt(1.3))
    assert [cleaned(s, volt(1.55)) for _ in range(HOLD_TICKS)] == [1.3] * HOLD_TICKS
    assert cleaned(s, volt(1.55)) is None
    assert cleaned(s, volt(1.2)) == 1.2                 # 讀到了就恢復，次數重算
    assert cleaned(s, volt(1.55)) == 1.2


def test_other_voltages_may_be_exactly_1_55():
    assert cleaned(Sanity(), volt(1.55, "Vcore")) == 1.55


def test_missing_voltage_stays_missing():
    s = Sanity()
    cleaned(s, volt(1.3))
    assert cleaned(s, volt(None)) is None               # 暫停讀取（guard）時不能變回舊數字


@pytest.mark.parametrize(("value", "shown"), [
    (141.95518493652344, None), (-657877.8125, None),   # 2026-11-07 真機看過的
    (57.5, 57.5), (0.0, 0.0), (100.0, 100.0),
    (100.4, 100.0), (-0.2, 0.0),                        # 取樣時間差的抖動：實際就是滿載／閒置，不是讀錯
    (None, None)])
def test_engine_load_outside_0_to_100(value, shown):
    assert cleaned(Sanity(), load(value)) == shown


@pytest.mark.parametrize(("name", "value"), [("GPU Power", 117.6), ("GPU Board Power", 104.4), ("GPU Core", 100.0)])
def test_only_engine_loads_are_limited(name, value):
    assert cleaned(Sanity(), load(value, name)) == value    # 功耗佔額定可以真的超過 100%


def test_every_part_of_the_tree_is_cleaned():
    child = volt(1.55)
    assert Sanity().clean([RawHardware("/x", "x", "Cpu", [], [RawHardware("/y", "y", "Cpu", [child])])]) is None
    assert child.value is None


class Glitchy(DemoSource):
    """示範資料，每一輪電壓與 3D 負載都讀錯。"""

    def __init__(self) -> None:
        super().__init__(seed=1)
        self.glitch = False

    def read(self) -> list[RawHardware]:
        hardware = super().read()
        if self.glitch:
            for hw in hardware:
                for part in hw.walk():
                    for sensor in part.sensors:
                        if sensor.name == CORE:
                            sensor.value = 1.55
                        elif sensor.name == "D3D 3D":
                            sensor.value = -657877.8125
        return hardware


def test_service_shows_cleaned_values_everywhere():
    source = Glitchy()
    service = SensorService(source, env=ENV)
    service.tick()
    good = next(s.value for hw in source.read() if hw.id == "/amdcpu/0" for s in hw.sensors if s.name == CORE)
    source.glitch = True
    service.tick()
    cpu = service.details("/amdcpu/0")
    power = next(sec for sec in cpu["sections"] if sec["title"] == "功耗與電壓")
    assert next(r for r in power["rows"] if r["label"] == "核心電壓")["value"] == round(good, 3) != 1.55
    gpu = service.details("/gpu-nvidia/0")
    bars = next(sec for sec in gpu["sections"] if sec["title"] == "負載")["bars"]["items"]
    assert "3D" not in [b["label"] for b in bars]       # 讀不到就不列，不是顯示 −657878%
    raw = [s for hw in service.raw() if hw["id"] == "/gpu-nvidia/0" for s in hw["sensors"] if s["name"] == "D3D 3D"]
    assert raw[0]["value"] is None


def test_intel_igpu_load_is_not_poisoned():
    """Intel 內顯的「負載」就是 D3D 3D：讀錯的值不能進卡片、走勢與黑盒子。"""
    hw = RawHardware("/gpu-intel-integrated/0", "Intel(R) UHD Graphics", "GpuIntel", [load(-657877.8125)])
    Sanity().clean([hw])
    snap = normalize([hw])
    assert "load" not in [s["key"] for d in snap["devices"] for s in d["stats"]]
    assert device_details([hw], snap, hw.id, {})["id"] == hw.id
