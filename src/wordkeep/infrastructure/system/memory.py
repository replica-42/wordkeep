"""查询系统的可用内存，识别内存分配失败。"""

import ctypes
import errno
import logging
import mmap
import sys
from pathlib import Path

logger = logging.getLogger(__name__)


class _MemoryStatus(ctypes.Structure):
    """对应 Win32 的 MEMORYSTATUSEX 结构，含可用物理内存和剩余提交额度。"""

    _fields_ = [
        ("length", ctypes.c_uint32),
        ("load", ctypes.c_uint32),
        ("total_phys", ctypes.c_uint64),
        ("avail_phys", ctypes.c_uint64),
        ("total_page_file", ctypes.c_uint64),
        ("avail_page_file", ctypes.c_uint64),
        ("total_virtual", ctypes.c_uint64),
        ("avail_virtual", ctypes.c_uint64),
        ("avail_extended_virtual", ctypes.c_uint64),
    ]


def _mac_available() -> int:
    """按 macOS 空闲页和非活跃页估算可用字节数。"""
    # HOST_VM_INFO 的前三项依次为空闲页、活跃页和非活跃页数。
    # 非活跃页可回收，因此预算包含第 0 项和第 2 项。
    lib = ctypes.CDLL(None)
    task = ctypes.c_uint32.in_dll(lib, "mach_task_self_")
    host = lib.mach_host_self()
    try:
        stats = (ctypes.c_uint32 * 1024)()
        count = ctypes.c_uint32(len(stats))
        if lib.host_statistics(host, 2, stats, ctypes.byref(count)) or count.value < 3:
            raise OSError("host_statistics failed")
        return (stats[0] + stats[2]) * mmap.PAGESIZE
    finally:
        lib.mach_port_deallocate(task, host)


def available_memory() -> int | None:
    """返回可供新分配使用的内存字节数，无法查询时返回 None。"""
    try:
        if sys.platform == "win32":
            status = _MemoryStatus()
            status.length = ctypes.sizeof(status)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                raise ctypes.WinError()
            # Windows 提交额度可能先于物理内存耗尽，按两者中较小的值调度。
            return min(int(status.avail_phys), int(status.avail_page_file))
        if sys.platform == "darwin":
            return _mac_available()
        if sys.platform.startswith("linux"):
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except OSError, ValueError, AttributeError, IndexError:
        logger.warning("Cannot query available memory", exc_info=True)
    return None


def is_allocation_error(error: Exception) -> bool:
    """识别 Python、操作系统和原生推理库报告的内存分配失败。

    >>> is_allocation_error(RuntimeError("bad allocation"))
    True
    >>> is_allocation_error(RuntimeError("invalid model"))
    False
    """
    if isinstance(error, MemoryError):
        return True
    if isinstance(error, OSError):
        # Windows 错误码 8、14 和 1455 分别对应内存不足、内存耗尽和提交额度耗尽。
        return error.errno == errno.ENOMEM or getattr(error, "winerror", 0) in (
            8,
            14,
            1455,
        )
    if isinstance(error, RuntimeError):
        message = str(error).lower()
        return "bad allocation" in message or "std::bad_alloc" in message
    return False
