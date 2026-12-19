"""這台 Windows 的狀態：是不是系統管理員、PawnIO 裝了沒、CPU 快取多大、哪些程式佔了顯存。只讀，不改任何東西。"""
from __future__ import annotations

import ctypes
import os
import re
import sys
from collections.abc import Iterable

PAWNIO_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PawnIO"
RELATION_CACHE = 2                          # LOGICAL_PROCESSOR_RELATIONSHIP 的 RelationCache


class _CacheDescriptor(ctypes.Structure):
    _fields_ = [("Level", ctypes.c_ubyte), ("Associativity", ctypes.c_ubyte), ("LineSize", ctypes.c_ushort),
                ("Size", ctypes.c_uint32), ("Type", ctypes.c_int)]


class _ProcessorInfo(ctypes.Union):
    _fields_ = [("Flags", ctypes.c_ubyte), ("NodeNumber", ctypes.c_uint32), ("Cache", _CacheDescriptor),
                ("Reserved", ctypes.c_ulonglong * 2)]


class _LogicalProcessorInformation(ctypes.Structure):
    _fields_ = [("ProcessorMask", ctypes.c_size_t), ("Relationship", ctypes.c_int), ("Info", _ProcessorInfo)]


def cpu_caches() -> dict[int, int]:
    """每一層快取的總大小（位元組），例如 {1: 524288, 2: 4194304, 3: 33554432}。
    用 Windows 的 GetLogicalProcessorInformation（不用系統管理員）；SMBIOS 的數字有時不準（這台 L3 報 32.5 MB）。"""
    if sys.platform != "win32":
        return {}
    try:
        get = ctypes.windll.kernel32.GetLogicalProcessorInformation
        length = ctypes.c_uint32(0)
        get(None, ctypes.byref(length))
        count = length.value // ctypes.sizeof(_LogicalProcessorInformation)
        if count <= 0:
            return {}
        items = (_LogicalProcessorInformation * count)()
        if not get(items, ctypes.byref(length)):
            return {}
    except (AttributeError, OSError):
        return {}
    return cache_totals((i.Info.Cache.Level, i.Info.Cache.Size) for i in items if i.Relationship == RELATION_CACHE)


def cache_totals(caches: Iterable[tuple[int, int]]) -> dict[int, int]:
    """(層級, 大小) → 每層加總。每筆是一顆實體快取（L1 的指令、資料各算一筆）。"""
    totals: dict[int, int] = {}
    for lvl, size in caches:
        totals[lvl] = totals.get(lvl, 0) + size
    return dict(sorted(totals.items()))


# ---- 每個程式用了多少顯存：Windows 的效能計數器「GPU Process Memory」----
# 用 Local Usage（實際放在顯存裡的量），不用 Dedicated Usage（工作管理員的「專用 GPU 記憶體」）：後者連沒放在顯存裡的也算，
# 2026-11-07 真機 dwm 被算成 24 GB、全部加起來 38 GB，但顯存只有 16 GB、整張卡只用了 11.85 GB（SPEC D34）。

GPU_MEMORY_COUNTER = r"\GPU Process Memory(*)\Local Usage"       # 英文名稱，中文版 Windows 也通用
PDH_MORE_DATA = 0x800007D2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_COMMAND_LINE_INFORMATION = 60
# 常見程式的中文說明（只是讓名單好認；認不得的照程式檔名）
KNOWN_PROGRAMS = {
    "dwm": "桌面視窗管理員（Windows 畫面）", "explorer": "檔案總管", "msedgewebview2": "WebView2（內嵌網頁）",
    "msedge": "Edge 瀏覽器", "chrome": "Chrome 瀏覽器", "firefox": "Firefox 瀏覽器",
    "searchhost": "Windows 搜尋", "startmenuexperiencehost": "開始功能表", "textinputhost": "輸入法",
    "csrss": "Windows 子系統", "shellexperiencehost": "Windows 介面（通知、工作列）",
    "cefviewwing": "StreamDock 的介面", "razerappengine": "Razer Synapse", "snippingtool": "剪取工具",
}
SCRIPT_HOSTS = frozenset({"python", "pythonw", "node", "java", "javaw", "dotnet", "electron",
                          "powershell", "pwsh", "cmd", "wscript", "cscript"})
# 命令列裡的腳本檔：一個參數裡可能還有別的字（powershell -Command "& 'D:\x\run.ps1' -Auto"），只取路徑那段。
# PowerShell、cmd 是 2026-12-13 加的：排程跑的備份腳本整批寫了 10 GB，畫面只寫「powershell」看不出是哪支。
SCRIPT_FILE = re.compile(r"[^\s'\"&;]+\.(?:py|pyw|js|mjs|cjs|jar|ps1|psm1|bat|cmd|vbs|wsf)(?=$|[\s'\";])", re.I)


class _FileTime(ctypes.Structure):
    _fields_ = [("Low", ctypes.c_uint32), ("High", ctypes.c_uint32)]


class _PdhRawCounter(ctypes.Structure):
    _fields_ = [("CStatus", ctypes.c_uint32), ("TimeStamp", _FileTime), ("FirstValue", ctypes.c_longlong),
                ("SecondValue", ctypes.c_longlong), ("MultiCount", ctypes.c_uint32)]


class _PdhRawCounterItem(ctypes.Structure):
    _fields_ = [("szName", ctypes.c_wchar_p), ("RawValue", _PdhRawCounter)]


class _UnicodeString(ctypes.Structure):
    _fields_ = [("Length", ctypes.c_ushort), ("MaximumLength", ctypes.c_ushort), ("Buffer", ctypes.c_wchar_p)]


class _ProcessEntry(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_uint32), ("cntUsage", ctypes.c_uint32), ("th32ProcessID", ctypes.c_uint32),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", ctypes.c_uint32),
                ("cntThreads", ctypes.c_uint32), ("th32ParentProcessID", ctypes.c_uint32),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", ctypes.c_uint32), ("szExeFile", ctypes.c_wchar * 260)]


def process_table() -> dict[int, tuple[str, int]]:
    """{pid: (執行檔名稱, 父程式 pid)}。用程式清單快照，不必打開程式，系統保護的程式（dwm、csrss）也拿得到名稱。"""
    if sys.platform != "win32":
        return {}
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snap = kernel32.CreateToolhelp32Snapshot(2, 0)                  # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return {}
    names: dict[int, tuple[str, int]] = {}
    try:
        entry = _ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        ok = kernel32.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(entry))
        while ok:
            names[entry.th32ProcessID] = (entry.szExeFile, entry.th32ParentProcessID)
            ok = kernel32.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(snap))
    return names


def pid_of_instance(name: str) -> int | None:
    """計數器的實例名稱 pid_1300_luid_0x…_phys_0 → 1300。"""
    m = re.match(r"pid_(\d+)_", name)
    return int(m.group(1)) if m else None


def gpu_memory_per_pid(samples: Iterable[tuple[str, int]]) -> dict[int, int]:
    """[(計數器實例名稱, 位元組)] → {pid: 位元組}。同一個程式在好幾張顯示卡上時取最多的那張，
    加起來的話可能比任何一張卡的顯存都大。"""
    usage: dict[int, int] = {}
    for name, used in samples:
        pid = pid_of_instance(name)
        if pid:
            usage[pid] = max(usage.get(pid, 0), used, 0)
    return usage


def gpu_memory_by_pid() -> dict[int, int]:
    """{pid: 實際放在顯存裡的位元組}。讀不到回傳空的。"""
    if sys.platform != "win32":
        return {}
    pdh = ctypes.windll.pdh
    query, counter = ctypes.c_void_p(), ctypes.c_void_p()
    if pdh.PdhOpenQueryW(None, None, ctypes.byref(query)) != 0:
        return {}
    try:
        if pdh.PdhAddEnglishCounterW(query, GPU_MEMORY_COUNTER, None, ctypes.byref(counter)) != 0:
            return {}
        if pdh.PdhCollectQueryData(query) != 0:
            return {}
        size, count = ctypes.c_uint32(0), ctypes.c_uint32(0)
        status = pdh.PdhGetRawCounterArrayW(counter, ctypes.byref(size), ctypes.byref(count), None)
        if status & 0xFFFFFFFF != PDH_MORE_DATA or size.value == 0:
            return {}
        buf = ctypes.create_string_buffer(size.value)
        if pdh.PdhGetRawCounterArrayW(counter, ctypes.byref(size), ctypes.byref(count), buf) != 0:
            return {}
        items = ctypes.cast(buf, ctypes.POINTER(_PdhRawCounterItem))
        return gpu_memory_per_pid((items[i].szName or "", items[i].RawValue.FirstValue) for i in range(count.value))
    finally:
        pdh.PdhCloseQuery(query)


def process_info(pid: int) -> tuple[str | None, str | None]:
    """(執行檔完整路徑, 命令列)。本體以系統管理員執行，大部分程式都查得到；查不到就是 None。"""
    if sys.platform != "win32":
        return None, None
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None, None
    handle = ctypes.c_void_p(handle)
    try:
        path = None
        size = ctypes.c_uint32(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            path = buf.value
        cmdline = None
        need = ctypes.c_uint32(0)
        nt = ctypes.windll.ntdll.NtQueryInformationProcess
        nt(handle, PROCESS_COMMAND_LINE_INFORMATION, None, 0, ctypes.byref(need))
        if need.value:
            raw = ctypes.create_string_buffer(need.value)
            if nt(handle, PROCESS_COMMAND_LINE_INFORMATION, raw, need.value, ctypes.byref(need)) == 0:
                us = ctypes.cast(raw, ctypes.POINTER(_UnicodeString)).contents
                cmdline = ctypes.wstring_at(ctypes.cast(us.Buffer, ctypes.c_void_p), us.Length // 2) if us.Buffer else None
        return path, cmdline
    finally:
        kernel32.CloseHandle(handle)


def describe_process(path: str | None, cmdline: str | None, pid: int) -> str:
    """畫面上的程式名稱：python（ComfyUI\\main.py）、dwm → 桌面視窗管理員（Windows 畫面）…"""
    if not path:
        return f"程式 {pid}"
    exe = re.split(r"[\\/]", path)[-1]
    stem = re.sub(r"\.exe$", "", exe, flags=re.I)
    if stem.lower() in KNOWN_PROGRAMS:
        return KNOWN_PROGRAMS[stem.lower()]
    if stem.lower() in SCRIPT_HOSTS and cmdline:
        args = re.findall(r'"([^"]*)"|(\S+)', cmdline)
        words = [a or b for a, b in args][1:]
        for i, w in enumerate(words):
            if w == "-m" and i + 1 < len(words):
                return f"{stem}（-m {words[i + 1]}）"
            if found := SCRIPT_FILE.search(w):
                parts = re.split(r"[\\/]", found.group(0))
                return f"{stem}（{'\\'.join(parts[-2:])}）"
    return stem


def ancestors(pid: int, table: dict[int, tuple[str, int]]) -> list[int]:
    """pid 的父、祖父…（到清單裡找不到為止；防止 pid 重複使用造成的迴圈）。"""
    chain: list[int] = []
    cur = table.get(pid, ("", 0))[1]
    while cur in table and cur not in chain and cur != pid:
        chain.append(cur)
        cur = table[cur][1]
    return chain


class _ServiceStatusProcess(ctypes.Structure):
    _fields_ = [("ServiceType", ctypes.c_uint32), ("CurrentState", ctypes.c_uint32),
                ("ControlsAccepted", ctypes.c_uint32), ("Win32ExitCode", ctypes.c_uint32),
                ("ServiceSpecificExitCode", ctypes.c_uint32), ("CheckPoint", ctypes.c_uint32),
                ("WaitHint", ctypes.c_uint32), ("ProcessId", ctypes.c_uint32), ("ServiceFlags", ctypes.c_uint32)]


class _EnumServiceStatusProcess(ctypes.Structure):
    _fields_ = [("ServiceName", ctypes.c_wchar_p), ("DisplayName", ctypes.c_wchar_p),
                ("Status", _ServiceStatusProcess)]


SC_MANAGER_ENUMERATE_SERVICE = 0x0004
SC_ENUM_PROCESS_INFO = 0
SERVICE_WIN32 = 0x30
SERVICE_ACTIVE = 0x1
ERROR_MORE_DATA = 234


def services_by_pid() -> dict[int, list[tuple[str, str]]]:
    """執行中的服務：pid → [(服務短名, 顯示名稱)]。唯讀（只要列舉權限，一般使用者也可以）；讀不到回傳空的。
    svchost 一個程式名稱底下跑的可能是 Windows Update、傳遞最佳化…，名單上要分得出來（SPEC D38）。"""
    if sys.platform != "win32":
        return {}
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    open_manager = advapi32.OpenSCManagerW
    open_manager.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)
    open_manager.restype = ctypes.c_void_p
    enum = advapi32.EnumServicesStatusExW
    enum.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                     ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32),
                     ctypes.POINTER(ctypes.c_uint32), ctypes.c_wchar_p)
    enum.restype = ctypes.c_int
    close = advapi32.CloseServiceHandle
    close.argtypes = (ctypes.c_void_p,)
    manager = open_manager(None, None, SC_MANAGER_ENUMERATE_SERVICE)
    if not manager:
        return {}
    try:
        size = 64 * 1024
        for _ in range(4):
            buffer = ctypes.create_string_buffer(size)
            needed, count, resume = ctypes.c_uint32(), ctypes.c_uint32(), ctypes.c_uint32()
            ok = enum(manager, SC_ENUM_PROCESS_INFO, SERVICE_WIN32, SERVICE_ACTIVE, buffer, size,
                      ctypes.byref(needed), ctypes.byref(count), ctypes.byref(resume), None)
            if ok:
                break
            if ctypes.get_last_error() != ERROR_MORE_DATA:
                return {}
            size += needed.value + 4096
        else:
            return {}
        rows = ctypes.cast(buffer, ctypes.POINTER(_EnumServiceStatusProcess))
        out: dict[int, list[tuple[str, str]]] = {}
        for i in range(count.value):
            row = rows[i]
            if row.Status.ProcessId and row.ServiceName:
                out.setdefault(row.Status.ProcessId, []).append((row.ServiceName, row.DisplayName or row.ServiceName))
        return out
    finally:
        close(manager)


# 常會大量讀寫的服務給中文名稱；其他照 Windows 的顯示名稱。
SERVICE_LABELS = {
    "wuauserv": "Windows Update", "dosvc": "傳遞最佳化（下載更新）", "bits": "背景傳送（下載更新）",
    "usosvc": "更新協調服務", "waasmedicsvc": "Windows Update 修復", "trustedinstaller": "Windows 模組安裝",
    "wsearch": "Windows 搜尋索引", "sysmain": "SysMain（預先載入）", "diagtrack": "診斷資料",
    "appxsvc": "App 安裝部署", "installservice": "Microsoft Store 安裝", "msiserver": "Windows Installer",
    "eventlog": "事件記錄", "cryptsvc": "密碼編譯服務", "defragsvc": "磁碟最佳化",
}


def service_label(services: list[tuple[str, str]]) -> str:
    names = [SERVICE_LABELS.get(name.lower(), display) for name, display in services]
    return names[0] if len(names) == 1 else f"{names[0]} 等 {len(names)} 個服務"


def process_name(pid: int, table: dict[int, tuple[str, int]], me: int,
                 info=process_info, services: dict[int, list[tuple[str, str]]] | None = None) -> str:
    """名單上的名稱。WebView2 是別的程式借用的內嵌網頁，改寫成「哪個程式的」：往上找第一個不是 WebView2 的父程式。
    svchost 給了 services 就附服務名稱：svchost（Windows Update）。"""
    path, cmdline = info(pid)
    exe = path or table.get(pid, ("", 0))[0] or None
    if exe and services and pid in services and re.search(r"(^|[\\/])svchost(\.exe)?$", exe, re.I):
        return f"svchost（{service_label(services[pid])}）"
    if exe and re.search(r"msedgewebview2(\.exe)?$", exe, re.I):
        chain = ancestors(pid, table)
        host = next((p for p in chain if not table[p][0].lower().startswith("msedgewebview2")), None)
        if host is not None:
            if host == me or me in ancestors(host, table):
                return "HWGlance 這個視窗（WebView2）"
            host_path, host_cmdline = info(host)
            return f"{describe_process(host_path or table[host][0], host_cmdline, host)} 的視窗（WebView2）"
    return describe_process(exe, cmdline, pid)


def gpu_processes() -> list[dict]:
    """用了顯存的程式：[{pid, created, protected, name, bytes}]，大的在前。created 是啟動時間（processes.created_at），
    「關閉」按鈕靠 pid＋它認出同一個程式（pid 會被重複使用）；查不到就是 None，那一行不給關。
    protected 是不能關的原因（系統程式、HWGlance 自己…，processes.protected_reason），有的就不出現按鈕。"""
    from .processes import created_at, protected_reason      # processes 也 import 這裡，放函式裡避免循環
    out = []
    usage = gpu_memory_by_pid()
    table = process_table() if usage else {}
    me = os.getpid()
    hosts = any(table.get(pid, ("", 0))[0].lower() == "svchost.exe" for pid in usage)
    services = services_by_pid() if hosts else None
    for pid, used in usage.items():
        if used <= 0:
            continue
        out.append({"pid": pid, "created": created_at(pid), "protected": protected_reason(pid, table, me),
                    "name": process_name(pid, table, me, services=services), "bytes": used})
    return sorted(out, key=lambda p: -p["bytes"])


def is_admin() -> bool:
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def pawnio_version() -> str | None:
    """跟 LHM 的 PawnIo.cs 同一個判斷：解除安裝清單裡 PawnIO 的 DisplayVersion。沒裝回傳 None。"""
    if sys.platform != "win32":
        return None
    import winreg
    for view in (0, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, PAWNIO_KEY, 0, winreg.KEY_READ | view) as k:
                value = winreg.QueryValueEx(k, "DisplayVersion")[0]
        except OSError:
            continue
        if value:
            return str(value)
    return None


WEBVIEW2_KEY = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
PAWNIO_SITE = "https://pawnio.eu"         # 官方網站，下載鈕連到 GitHub namazso/PawnIO.Setup 的 PawnIO_setup.exe


def webview2_version() -> str | None:
    """Edge WebView2 Runtime 的版本（跟 pywebview 一樣看 EdgeUpdate 的登錄；這台在 WOW6432Node 底下）。沒裝回傳 None。
    沒有的話 pywebview 會退回舊的 IE 引擎，介面會是一片空白，所以 core.Window 改用預設瀏覽器開。"""
    if sys.platform != "win32":
        return None
    import winreg
    for hive, path in ((winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\{WEBVIEW2_KEY}"),
                       (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\{WEBVIEW2_KEY}"),
                       (winreg.HKEY_CURRENT_USER, rf"SOFTWARE\{WEBVIEW2_KEY}")):
        try:
            with winreg.OpenKey(hive, path) as k:
                value = str(winreg.QueryValueEx(k, "pv")[0] or "")
        except OSError:
            continue
        if value and value != "0.0.0.0":
            return value
    return None


def hints(kind: str, admin: bool, pawnio: str | None) -> list[str]:
    """畫面上方要提醒的事：為什麼有些溫度讀不到、怎麼補（網址在畫面上是可以點的連結）。
    別台第一次開最常碰到這兩個：沒按「是」給權限、沒裝 PawnIO。"""
    if kind == "demo":
        return ["示範資料：數字是模擬的，不是這台電腦的讀數"]
    out = []
    if not admin:
        out.append("沒有以系統管理員執行：CPU、主機板、硬碟的溫度讀不到。重新開 HWGlance，跳出權限視窗時按「是」")
    if pawnio is None:
        out.append(f"還沒安裝 PawnIO 驅動：CPU 與主機板的溫度讀不到。到 {PAWNIO_SITE} 下載安裝（要系統管理員），"
                   "裝好後重開 HWGlance")
    return out
