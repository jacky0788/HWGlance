"""用一次 Windows 查詢取得程式 I/O 計數。"""
from __future__ import annotations

import ctypes
import os
import struct
import sys
import time
from collections.abc import Iterable

from .. import system
from .tracker import ProcessKey, ProcessReading

SYSTEM_PROCESS_INFORMATION = 5
STATUS_INFO_LENGTH_MISMATCH = 0xC0000004
MAX_BUFFER = 64 * 1024 * 1024

# phnt 的 SYSTEM_PROCESS_INFORMATION（64 位元，UNICODE_STRING 在 x64／ARM64 按 8 位元組對齊）。
NEXT_ENTRY = 0x00
CREATE_TIME = 0x20
IMAGE_LENGTH = 0x38
IMAGE_BUFFER = 0x40
PID = 0x50
PARENT_PID = 0x58
# 0xD0 起是 Read／Write／OtherOperationCount（次數），接著才是 Read／Write／OtherTransferCount（位元組）。
# 2026-12-06 原本誤寫成 0xE0／0xE8（讀到 OtherOperationCount 與 ReadTransferCount），寫 8 MB 只增加約 1 KB；
# test_windows_io_matches_own_counter 跟 GetProcessIoCounters 比對抓到的。
READ_TRANSFER = 0xE8
WRITE_TRANSFER = 0xF0
HEADER_SIZE = 0x100
# 上面的 Transfer 是程式呼叫寫入的量，管線、程式間傳資料也算。執行緒清單後面接著 PROCESS_DISK_COUNTERS：
# BytesRead、BytesWritten、ReadOperationCount、WriteOperationCount、FlushOperationCount，只算真的讀寫硬碟的量。
# 2026-12-19 真機：HYPHelper 一分鐘 Transfer 60 MB、硬碟 0（SPEC D39）。沒有這段的 Windows 退回 Transfer。
THREAD_COUNT = 0x04
THREAD_SIZE = 0x50
DISK_COUNTERS_SIZE = 40


class LastInput(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("tick", ctypes.c_uint32)]


class MemoryStatus(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
        (name, ctypes.c_uint64) for name in ("total", "avail", "page_total", "page_avail", "virtual_total",
                                             "virtual_avail", "extended")]


SERVICES_TTL = 60


class WindowsProcessIo:
    def __init__(self) -> None:
        self._buffer = None
        self.source: str | None = None       # disk／logical，第一次取樣決定後不換（兩種累計不能相減）
        self._services: dict[int, list[tuple[str, str]]] = {}
        self._services_at = float("-inf")

    def services(self) -> dict[int, list[tuple[str, str]]]:
        """pid → 服務（svchost 跑的是什麼），一分鐘查一次。"""
        now = time.monotonic()
        if now - self._services_at >= SERVICES_TTL:
            self._services, self._services_at = system.services_by_pid(), now
        return self._services

    def memory_load(self) -> float | None:
        """實體記憶體用了幾 %（判斷 System 一直寫是不是分頁檔）。"""
        status = MemoryStatus(ctypes.sizeof(MemoryStatus))
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return float(status.load)

    def _open(self) -> None:
        if sys.platform != "win32" or ctypes.sizeof(ctypes.c_void_p) != 8:
            raise OSError("程式讀寫計數只支援 64 位元 Windows。")
        ntdll = ctypes.WinDLL("ntdll")
        self._query = ntdll.NtQuerySystemInformation
        self._query.argtypes = (ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32))
        self._query.restype = ctypes.c_uint32
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._last_input = user32.GetLastInputInfo
        self._last_input.argtypes = (ctypes.POINTER(LastInput),)
        self._last_input.restype = ctypes.c_int
        kernel32 = ctypes.WinDLL("kernel32")
        self._tick = kernel32.GetTickCount
        self._tick.argtypes = ()
        self._tick.restype = ctypes.c_uint32
        self._buffer = ctypes.create_string_buffer(256 * 1024)

    def sample(self, *, only_pid: int | None = None) -> list[ProcessReading]:
        if self._buffer is None:
            self._open()
        needed = ctypes.c_uint32()
        while True:
            status = self._query(SYSTEM_PROCESS_INFORMATION, self._buffer, len(self._buffer), ctypes.byref(needed))
            if status == 0:
                return self._parse(needed.value, only_pid)
            if status != STATUS_INFO_LENGTH_MISMATCH:
                raise OSError(f"讀取程式計數失敗（0x{status:08X}）。")
            size = max(2 * len(self._buffer), needed.value + 65536)
            if size > MAX_BUFFER:
                raise OSError("程式計數資料超出緩衝區上限。")
            self._buffer = ctypes.create_string_buffer(size)

    def _parse(self, length: int, only_pid: int | None) -> list[ProcessReading]:
        buffer = self._buffer
        base, offset = ctypes.addressof(buffer), 0
        rows = []
        while offset + HEADER_SIZE <= length <= len(buffer):
            step = struct.unpack_from("<I", buffer, offset + NEXT_ENTRY)[0]
            pid = struct.unpack_from("<Q", buffer, offset + PID)[0]
            if pid and (only_pid is None or pid == only_pid):
                created = struct.unpack_from("<Q", buffer, offset + CREATE_TIME)[0]
                parent = struct.unpack_from("<Q", buffer, offset + PARENT_PID)[0]
                read = struct.unpack_from("<Q", buffer, offset + READ_TRANSFER)[0]
                write = struct.unpack_from("<Q", buffer, offset + WRITE_TRANSFER)[0]
                size = struct.unpack_from("<H", buffer, offset + IMAGE_LENGTH)[0]
                pointer = struct.unpack_from("<Q", buffer, offset + IMAGE_BUFFER)[0]
                exe = ""
                if size and size % 2 == 0 and base <= pointer <= base + length - size:
                    start = pointer - base
                    exe = buffer[start:start + size].decode("utf-16-le", errors="replace")
                    exe = exe.replace("\\", "/").rsplit("/", 1)[-1]
                extra = offset + HEADER_SIZE + THREAD_SIZE * struct.unpack_from("<I", buffer, offset + THREAD_COUNT)[0]
                end = offset + step if step else length
                if size and base + offset <= pointer < base + end:
                    end = pointer - base            # 名稱接在計數後面；舊版 Windows 沒有計數，名稱直接接在執行緒後面
                disk = struct.unpack_from("<QQ", buffer, extra) if extra + DISK_COUNTERS_SIZE <= end else None
                rows.append((pid, created, exe or ("System" if pid == 4 else ""), read, write, parent, disk))
                if only_pid is not None:
                    return self._readings(rows)
            if not step:
                return self._readings(rows)
            if step < HEADER_SIZE:
                break
            offset += step
        raise OSError("程式計數資料的長度不正確。")

    def _readings(self, rows: list[tuple]) -> list[ProcessReading]:
        if self.source is None and rows:
            self.source = "disk" if all(row[6] is not None for row in rows) else "logical"
        if self.source != "disk":
            return [ProcessReading(*row[:6]) for row in rows]
        return [ProcessReading(pid, created, exe, *disk, parent)
                for pid, created, exe, _, _, parent, disk in rows if disk is not None]

    def idle_seconds(self) -> float:
        if self._buffer is None:
            self._open()
        info = LastInput(ctypes.sizeof(LastInput), 0)
        if not self._last_input(ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        return ((self._tick() - info.tick) & 0xFFFFFFFF) / 1000

    def display_names(self, readings: Iterable[ProcessReading], keys: set[ProcessKey]) -> dict[ProcessKey, str]:
        table = {p.pid: (p.exe, p.parent) for p in readings}
        me = os.getpid()
        services = self.services()
        return {p.key: system.process_name(p.pid, table, me, services=services) for p in readings if p.key in keys}
