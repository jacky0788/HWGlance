"""詳細資訊（點硬體跳出的視窗）：用示範資料＋示範規格整理，不碰硬體。"""
from __future__ import annotations

import inspect
import re

from conftest import sensor

from hwglance import paths
from hwglance.sensors import details
from hwglance.sensors.demo import DemoSource, IntelLaptopDemo
from hwglance.sensors.details import device_details
from hwglance.sensors.model import RawHardware
from hwglance.sensors.normalize import normalize


def build(device_id: str, specs: dict | None = None) -> dict | None:
    demo = DemoSource(seed=1)
    tree = demo.read()
    return device_details(tree, normalize(tree), device_id, demo.specs() if specs is None else specs)


def section(detail: dict, title: str) -> dict:
    return next(s for s in detail["sections"] if s["title"] == title)


def rows(sec: dict) -> dict[str, dict]:
    return {r["label"]: r for r in sec.get("rows", [])}


def test_cpu_has_specs_temperatures_and_per_core_table():
    d = build("/amdcpu/0")
    assert [s["title"] for s in d["sections"]] == ["規格", "溫度", "負載", "時脈", "每個核心", "功耗與電壓"]   # 全部都有歸類
    spec = rows(section(d, "規格"))
    assert section(d, "規格")["facts"] and "型號" not in spec                    # 視窗標題就是型號
    assert spec["腳位"]["value"] == "AM4" and spec["核心／執行緒"]["value"] == "8 核心、16 執行緒"
    assert spec["最高時脈"]["value"] == 4.85 and spec["快取"]["value"] == "L1 512 KB・L2 4 MB・L3 32 MB"
    temps = rows(section(d, "溫度"))
    head = temps["CPU 溫度（Tctl/Tdie）"]
    assert head["temp"] and head["unit"] == "°C" and head["level"] in ("ok", "warm", "hot") and head["note"]
    assert (head["warm"], head["hot"]) == (80, 90)                             # 畫橫條用
    ccd = temps["CCD1（瞬間）"]                                                 # CCD 只在詳細資訊出現，附說明
    assert "主機板量的 CPU 溫度" in temps and "level" not in ccd and ccd["warm"] == head["warm"]   # 借門檻畫，但不分等級
    load = section(d, "負載")
    assert len(load["bars"]["items"]) == 16 and load["bars"]["max"] == 100 and load["bars"]["dense"]
    table = section(d, "每個核心")["table"]
    assert [c["label"] for c in table["columns"]] == ["時脈", "實際時脈", "倍頻", "功耗", "VID"]
    assert len(table["rows"]) == 8 and table["rows"][0]["label"] == "核心 1"


def test_gpu_lists_engines_vram_fans_and_driver():
    d = build("/gpu-nvidia/0")
    spec = rows(section(d, "規格"))
    assert spec["顯存容量"]["value"] == 16 and spec["驅動版本"]["value"] == "610.88"
    assert "熱點" not in rows(section(d, "溫度"))                              # RTX 50 沒有
    engines = [i["label"] for i in section(d, "負載")["bars"]["items"]]
    assert engines[:4] == ["3D", "影片編碼", "影片解碼", "複製"]
    assert rows(section(d, "顯存"))["借用的系統記憶體"] == {"label": "借用的系統記憶體", "value": 290, "unit": "MB",
                                                       "note": "顯存不夠時借用系統記憶體的量"}
    assert len(section(d, "風扇")["table"]["rows"]) == 2
    assert rows(section(d, "PCIe 傳輸"))["接收"]["unit"] in ("KB/s", "MB/s")
    assert "溢位" in section(d, "PCIe 傳輸")["note"]                           # 超過 4 GiB/s 擋不到，只能寫明
    power = rows(section(d, "功耗與電壓"))
    assert "瞬間超過 100%" in power["功耗佔額定"]["note"] and "整卡功耗佔額定" in power
    assert all(s["title"] != "其他讀數" for s in d["sections"])               # 其他 D3D 引擎不列


def test_gpu_memory_users_only_over_100_mb():
    demo = DemoSource(seed=1)
    tree = demo.read()
    d = device_details(tree, normalize(tree), "/gpu-nvidia/0", demo.specs(), demo.gpu_processes())
    titles = [s["title"] for s in d["sections"]]
    assert titles.index("顯存被誰佔用") == titles.index("顯存") + 1
    sec = section(d, "顯存被誰佔用")
    users = sec["ranking"]["items"]                       # 排行，不是一般讀數的「名稱：數值」
    assert "rows" not in sec and sec["measure"] == "data" and sec["ranking"]["total"] == {"value": 15.9, "unit": "GB"}
    assert all(r["unit"] in ("MB", "GB") for r in users) and "Discord" not in [r["label"] for r in users]   # 64 MB 不列
    assert users[0]["label"].startswith("桌面視窗管理員") or users[0]["label"].startswith("python")
    razer = next(r for r in users if r["label"] == "RazerAppEngine")
    assert (razer["value"], razer["unit"], razer["note"]) == (114, "MB", "PID 20432") and 0 < razer["share"] < 0.01
    assert users[0]["share"] == max(r["share"] for r in users) <= 1
    none = device_details(tree, normalize(tree), "/gpu-nvidia/0", {}, [{"pid": 1, "name": "x", "bytes": 5}])
    assert "目前沒有程式超過" in section(none, "顯存被誰佔用")["info"] and "ranking" not in section(none, "顯存被誰佔用")
    assert "顯存被誰佔用" not in [s["title"] for s in build("/gpu-nvidia/0")["sections"]]   # 查不到就不列


def test_memory_user_over_the_whole_card_is_not_listed():
    """同一張卡上不可能有程式用得比整張卡還多：這種數字不是實際佔用，不列（長條也不能夾成滿的假裝沒事）。"""
    demo = DemoSource(seed=1)
    tree = demo.read()
    procs = [{"pid": 1, "name": "假的", "bytes": 26 * 2**30}, {"pid": 2, "name": "真的", "bytes": 2 * 2**30}]
    d = device_details(tree, normalize(tree), "/gpu-nvidia/0", {}, procs)
    assert [r["label"] for r in section(d, "顯存被誰佔用")["ranking"]["items"]] == ["真的"]


def _vram_ranking(used_mb: float, procs_mb: list[float]) -> dict:
    tree = DemoSource(seed=1).read()
    gpu = next(hw for hw in tree if hw.id == "/gpu-nvidia/0")
    next(s for s in gpu.sensors if s.name == "GPU Memory Used").value = used_mb
    procs = [{"pid": i, "name": f"程式{i}", "bytes": int(mb * 2**20)} for i, mb in enumerate(procs_mb, 1)]
    return section(device_details(tree, normalize(tree), "/gpu-nvidia/0", {}, procs), "顯存被誰佔用")["ranking"]


def test_memory_users_add_up_to_the_card_usage():
    """排行只列大的、Windows 也沒有全部算到程式頭上：合計要補到等於「已用」，不然看起來對不上（SPEC D40）。"""
    summary = _vram_ranking(8192, [3072, 2048, 60, 40])["summary"]
    assert [(r["label"], r["value"], r["unit"]) for r in summary] == [
        ("上面 2 個程式", 5.0, "GB"), ("其他 2 個程式", 100, "MB"), ("沒有算到程式頭上的", 2.9, "GB"),
        ("合計（整張卡已用）", 8.0, "GB")]
    assert "其他" not in " ".join(r["label"] for r in _vram_ranking(8192, [3072])["summary"])


def test_memory_users_over_card_usage_are_not_forced_to_add_up():
    assert "summary" not in _vram_ranking(4096, [3072, 2048])        # 共用的畫面重複算，加起來比「已用」多


def test_vram_reading_over_the_card_is_treated_as_unreadable():
    demo = DemoSource(seed=1)
    tree = demo.read()
    gpu = next(hw for hw in tree if hw.id == "/gpu-nvidia/0")
    wrong = {("SmallData", "GPU Memory Used"): 26000.0, ("SmallData", "GPU Memory Free"): 26000.0,
             ("SmallData", "D3D Dedicated Memory Used"): 26000.0, ("Load", "GPU Memory"): 160.0}
    for s in gpu.sensors:
        s.value = wrong.get((s.type, s.name), s.value)
    snap = normalize(tree)
    card = next(x for x in snap["devices"] if x["id"] == "/gpu-nvidia/0")
    assert "vram" not in [s["key"] for s in card["stats"]]              # 不是夾成 16 GB：那樣看起來像真的滿了
    shown = rows(section(device_details(tree, snap, "/gpu-nvidia/0", {}), "顯存"))
    assert set(shown) == {"借用的系統記憶體"}                             # 這一項本來就不是顯存，不受總量限制
    others = [r["label"] for s in device_details(tree, snap, "/gpu-nvidia/0", {})["sections"]
              if s["title"] == "其他讀數" for r in s.get("rows", [])]
    assert not any("Memory" in x or "顯存" in x for x in others)         # 讀錯的也不會跑到「其他讀數」


def test_vram_near_full_still_shows():
    demo = DemoSource(seed=1)
    tree = demo.read()
    gpu = next(hw for hw in tree if hw.id == "/gpu-nvidia/0")
    for s in gpu.sensors:
        if s.name in ("GPU Memory Used", "D3D Dedicated Memory Used"):
            s.value = 16303.0 if s.name == "GPU Memory Used" else 16384.0   # 總量是扣掉保留區的，Windows 數到的可以略多
    snap = normalize(tree)
    card = next(x for x in snap["devices"] if x["id"] == "/gpu-nvidia/0")
    assert next(s for s in card["stats"] if s["key"] == "vram")["value"] == 16303
    shown = rows(section(device_details(tree, snap, "/gpu-nvidia/0", {}), "顯存"))
    assert "已用" in shown and "Windows 統計的已用" not in shown                 # 同一件事只列一個
    next(s for s in gpu.sensors if s.name == "GPU Memory Used").value = None
    assert "Windows 統計的已用" in rows(section(device_details(tree, snap, "/gpu-nvidia/0", {}), "顯存"))


def test_cpu_optional_fan_shows_no_percent():
    """真機控制值固定 100%，轉速卻跟著 CPU 風扇（65% 時 1424 RPM），這個 % 不準（SPEC D36）。"""
    d = build("/motherboard")
    cells = {r["label"]: r["cells"] for r in section(d, "風扇")["table"]["rows"]}
    assert cells["CPU 副風扇"][0] > 0 and cells["CPU 副風扇"][1] is None
    assert cells["CPU 風扇"][1] is not None


def test_disk_busy_note_explains_read_can_exceed_total():
    assert "看「忙碌」" in section(build("/nvme/5"), "讀寫")["note"]        # 真機：忙碌 38%、讀取忙碌 100%


def test_impossible_temperature_peak_is_not_shown():
    demo = DemoSource(seed=1)
    tree = demo.read()
    core = next(s for hw in tree if hw.id == "/gpu-nvidia/0" for s in hw.sensors if s.name == "GPU Core")
    core.max = 255.0
    snap = normalize(tree)
    gpu = next(x for x in snap["devices"] if x["id"] == "/gpu-nvidia/0")
    assert next(t for t in gpu["temps"] if t["name"] == "GPU Core")["max"] is None
    assert rows(section(device_details(tree, snap, "/gpu-nvidia/0", {}), "溫度"))["核心"]["max"] is None


def test_sections_say_what_they_measure():
    """前端照 measure 配圖示與數值顏色：同一個視窗裡負載、時脈、功耗…一眼分得開（使用者 2026-11-01）。"""
    measures = {s["title"]: s.get("measure") for s in build("/gpu-nvidia/0")["sections"]}
    assert measures == {"規格": None, "溫度": "temp", "負載": "load", "時脈": "clock", "顯存": "data",
                        "功耗與電壓": "power", "風扇": "fan", "PCIe 傳輸": "flow"}
    assert section(build("/motherboard"), "電壓")["measure"] == "power"
    assert section(build("/ram"), "實體記憶體")["measure"] == "data"
    assert section(build("/nvme/5"), "讀寫")["measure"] == "flow"


def test_board_shows_bios_fans_with_unplugged_and_voltages():
    d = build("/motherboard")
    spec = rows(section(d, "規格"))
    assert spec["BIOS 版本"]["value"] == "5021" and spec["感測晶片"]["value"] == "Nuvoton NCT6798D"
    fans = {r["label"]: r["cells"] for r in section(d, "風扇")["table"]["rows"]}
    assert fans["水冷幫浦"] == ["沒接", None] and list(fans)[0] == "CPU 風扇"
    unplugged = [cells[0] == "沒接" for cells in fans.values()]
    assert unplugged == sorted(unplugged)                                      # 沒接的排最後
    volts = rows(section(d, "電壓"))
    assert volts["+12V"]["value"] == 12.192 and volts["主機板電池"]["note"]


def test_memory_lists_slots_including_empty_ones():
    d = build("/ram")
    spec = section(d, "規格")
    assert rows(spec)["總容量"]["value"] == 64 and rows(spec)["Windows 可用"]["value"] < 64
    assert rows(spec)["插了幾條"]["value"] == "2 條（共 4 個插槽）"
    slots = {r["label"]: r["cells"] for r in section(d, "插槽")["table"]["rows"]}
    assert slots["DIMM_A1"][0] == "（空）" and slots["DIMM_A2"][:4] == ["A-DATA", "AX4U360032G18I-BWHD3", 32, 3600]
    assert rows(spec)["溫度感測器"]["value"] == "沒有"


def test_storage_health_temperatures_and_units():
    d = build("/nvme/5")
    spec = rows(section(d, "規格"))
    assert spec["韌體版本"]["value"] == "ECFA17.1" and (spec["容量"]["value"], spec["容量"]["unit"]) == (2.0, "TB")
    health = rows(section(d, "健康"))
    assert health["Windows 判斷"]["value"] == "良好" and health["總寫入量"]["unit"] == "TB"
    assert health["備用空間"]["info"] == "低於 5% 要注意" and health["通電時數"]["info"] == "約 162 天"
    assert "剩餘壽命" in health and "已用壽命" not in health                      # 加起來是 100，只列一個
    assert "介面" not in spec                                                   # 「NVMe SSD」已經說了
    temps = rows(section(d, "溫度"))
    assert temps["警告溫度"]["value"] == 71 and "level" not in temps["警告溫度"]       # 門檻不是讀數
    hdd = rows(section(build("/hdd/1"), "規格"))
    assert hdd["類型"]["value"] == "機械硬碟" and hdd["介面"]["value"] == "SATA" and "轉速" not in hdd           # 這台 Windows 回報不知道轉速
    with_rpm = rows(section(build("/hdd/1", specs={"disks": {"1": {"rpm": 7200}}}), "規格"))
    assert with_rpm["轉速"]["value"] == 7200


def test_without_specs_and_unknown_devices():
    d = build("/amdcpu/0", specs={})
    assert "規格" not in [s["title"] for s in d["sections"]]                     # 讀不到規格就不列（型號在標題）
    assert build("/nope") is None


def test_unknown_sensors_end_up_in_others():
    hw = RawHardware("/powermonitor/0", "WireView Pro", "PowerMonitor", [
        sensor("/powermonitor/0", "Temperature", 0, "Connector", 41.0),
        sensor("/powermonitor/0", "Current", 0, "12V", 24.5)])
    d = device_details([hw], normalize([hw]), "/powermonitor/0")
    assert rows(section(d, "溫度"))["Connector"]["value"] == 41.0
    other = section(d, "其他讀數")
    assert rows(other)["12V"]["unit"] == "A" and rows(other)["12V"]["measure"] == "power"   # 什麼都有，每行自己帶
    assert "measure" not in other


def test_intel_core_temperatures_go_into_the_core_table():
    """十幾個核心各一行會把溫度那段塞滿：放進每個核心的表，跟時脈同一列（SPEC D43）。"""
    tree = IntelLaptopDemo(seed=1).read()
    d = device_details(tree, normalize(tree), "/intelcpu/0", {})
    table = section(d, "每個核心")["table"]
    assert table["columns"][0] == {"label": "溫度", "unit": "°C", "temp": True}
    assert len(table["rows"]) == 14 and all(20 < r["cells"][0] < 110 for r in table["rows"])
    assert not [x for x in rows(section(d, "溫度")) if x.startswith(("效能核", "節能核"))]
    assert "其他讀數" not in [s["title"] for s in d["sections"]]


def test_dialog_layout_uses_real_section_titles():
    """前端照段落名稱分左右欄（DetailDialog.tsx 的 RIGHT、WIDE、OTHERS）：後端改名稱，前端要一起改。"""
    file = paths.APP_ROOT / "frontend" / "src" / "features" / "details" / "DetailDialog.tsx"
    if not file.is_file():
        return
    layout = file.read_text(encoding="utf-8").split("const RIGHT", 1)[1].split("function columns", 1)[0]
    used = set(re.findall(r'"([^"]+)"', layout))
    titles = set(re.findall(r'_section\(\s*"([^"]+)"', inspect.getsource(details)))
    assert used and used <= titles, used - titles
