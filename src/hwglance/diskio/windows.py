"""用一次 Windows 查詢取得程式 I/O 計數。"""
from __future__ import annotations

import ctypes
import os
import struct
import sys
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


class LastInput(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("tick", ctypes.c_uint32)]


class WindowsProcessIo:
    def __init__(self) -> None:
        self._buffer = None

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
        out = []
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
                out.append(ProcessReading(pid, created, exe or ("System" if pid == 4 else ""), read, write, parent))
                if only_pid is not None:
                    return out
            if not step:
                return out
            if step < HEADER_SIZE:
                break
            offset += step
        raise OSError("程式計數資料的長度不正確。")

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
        return {p.key: system.process_name(p.pid, table, me) for p in readings if p.key in keys}
