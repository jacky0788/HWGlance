"""網路速度（network.py）：計數相減、重設、睡眠、挑網路卡；不讀這台的網路卡。"""
from __future__ import annotations

import ctypes
from dataclasses import replace

from hwglance.mini.items import DEFAULT_ORDER, rows
from hwglance.network import FILTER, HARDWARE, Adapter, DemoNetwork, NetworkMeter, _IfRow2, adapter_from
from hwglance.sensors.demo import DemoSource
from hwglance.sensors.service import SensorService

ENV = {"admin": True, "pawnio": "2.2.0"}
LAN = Adapter(1, "乙太網路", "NIC", False, 1_000_000_000, 5_000, 1_000)
WIFI = Adapter(2, "Wi-Fi", "WLAN", True, 866_000_000, 0, 0)


class Fake:
    def __init__(self, *steps):
        self.steps = iter(steps)                       # (時間, [網路卡])
        self.now = 0.0

    def read(self):
        self.now, adapters = next(self.steps)
        return adapters

    def meter(self):
        return NetworkMeter(self.read, lambda: self.now)


def test_speed_is_the_difference_over_time():
    m = Fake((10, [LAN]), (12, [replace(LAN, received=25_000, sent=2_000)]),
             (13, [replace(LAN, received=26_000, sent=2_000)])).meter()
    first = m.read()
    assert first["down"] is None and first["peakDown"] is None and first["adapters"][0]["down"] is None
    second = m.read()
    assert (second["down"], second["up"]) == (10_000, 500)
    third = m.read()
    assert (third["down"], third["up"]) == (1_000, 0)
    assert (third["peakDown"], third["peakUp"], third["totalDown"], third["totalUp"]) == (10_000, 500, 21_000, 1_000)


def test_adapters_add_up_and_a_new_one_waits_a_round():
    m = Fake((0, [LAN]), (1, [replace(LAN, received=6_000), WIFI]),
             (2, [replace(LAN, received=7_000), replace(WIFI, received=300)])).meter()
    m.read()
    second = m.read()
    assert second["down"] == 1_000 and second["adapters"][1]["down"] is None
    assert m.read()["down"] == 1_300


def test_counter_reset_sleep_and_unplugged():
    m = Fake((0, [LAN]), (1, [replace(LAN, received=10, sent=10)]), (3600, [replace(LAN, received=9_010, sent=10)]),
             (3601, [])).meter()
    m.read()
    reset = m.read()
    assert reset["down"] is None and reset["totalDown"] == 0
    woke = m.read()
    assert woke["down"] is None and woke["totalDown"] == 9_000        # 量照算，速度不算
    gone = m.read()
    assert gone["down"] is None and gone["adapters"] == [] and gone["totalDown"] == 9_000


def test_only_connected_hardware_counts():
    assert ctypes.sizeof(_IfRow2) == 1352                             # 跟 netioapi.h 的 MIB_IF_ROW2 一樣
    row = _IfRow2(luid=7, flags=HARDWARE, oper=1, type=71, rxSpeed=2 ** 64 - 1, inOctets=5, outOctets=6)
    for i, ch in enumerate("Wi-Fi"):
        row.alias[i] = ord(ch)
    a = adapter_from(row)
    assert a == Adapter(7, "Wi-Fi", "", True, None, 5, 6)
    row.flags = 0                                                     # VPN、虛擬網路卡
    assert adapter_from(row) is None
    row.flags = HARDWARE | FILTER
    assert adapter_from(row) is None
    row.flags, row.oper = HARDWARE, 2                                 # 沒接線
    assert adapter_from(row) is None


def test_snapshot_and_history():
    clock = iter(float(i) for i in range(1000))
    service = SensorService(DemoSource(seed=1), env=ENV, network=DemoNetwork(lambda: next(clock)))
    service.open()
    service.tick()
    service.tick()
    snap = service.snapshot()
    assert snap["network"]["down"] > 0
    series = service.history.window(60)["series"]
    assert series["network#down"] == [None, snap["network"]["down"]] and len(series["network#up"]) == 2


def test_a_broken_reader_does_not_stop_the_sensors():
    def broken():
        raise OSError("x")
    service = SensorService(DemoSource(seed=1), env=ENV, network=NetworkMeter(broken))
    service.open()
    service.tick()
    assert service.snapshot()["network"] is None and service.snapshot()["devices"]


def test_mini_shows_speed_in_bits():
    def shown(down, up):
        row = rows({"network": {"down": down, "up": up}}, ("net.down", "net.up"), DEFAULT_ORDER)[0]
        assert row.group == "net" and row.tone == "kind:network"
        return [s.text for s in row.segs]
    assert shown(12_500_000, 50_000) == ["↓", "100", "Mbps", "↑", "400", "Kbps"]
    assert shown(550_000, 250_000_000) == ["↓", "4.4", "Mbps", "↑", "2.00", "Gbps"]
    assert shown(None, 0) == ["↓", "—", "↑", "0", "Kbps"]
    assert [s.text for s in rows({}, ("net.down",), DEFAULT_ORDER)[0].segs] == ["↓", "—"]
