"""Read the current memory budget before scheduling full-model inference."""

import ctypes
import errno
import logging
import mmap
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

# The 4096-word model plans 142 MiB for encode and 1293 MiB for tag.
# Allow for the interpreter, weights and temporary tensors as well.
MODEL_BUDGET = 2 * 1024**3
SYSTEM_RESERVE = 1024**3


class _MemoryStatus(ctypes.Structure):
    """Win32 MEMORYSTATUSEX, including the current commit headroom."""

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
    # mach/host_info.h, mach/vm_statistics.h: HOST_VM_INFO starts with the
    # free, active and inactive page counts. Inactive pages are reclaimable.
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
    """Bytes available for new allocations, or None when the query fails."""
    try:
        if sys.platform == "win32":
            status = _MemoryStatus()
            status.length = ctypes.sizeof(status)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                raise ctypes.WinError()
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


def worker_limit(cpu_limit: int, available: int | None) -> int:
    if available is None:
        return 1
    return max(1, min(cpu_limit, (available - SYSTEM_RESERVE) // MODEL_BUDGET))


def is_allocation_error(error: Exception) -> bool:
    if isinstance(error, MemoryError):
        return True
    if isinstance(error, OSError):
        # ERROR_NOT_ENOUGH_MEMORY, ERROR_OUTOFMEMORY, ERROR_COMMITMENT_LIMIT
        return error.errno == errno.ENOMEM or getattr(error, "winerror", 0) in (
            8,
            14,
            1455,
        )
    if isinstance(error, RuntimeError):
        message = str(error).lower()
        return "bad allocation" in message or "std::bad_alloc" in message
    return False
