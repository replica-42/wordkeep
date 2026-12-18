"""验证各平台的内存预算与分配失败识别规则。"""

import ctypes
import errno
from types import SimpleNamespace

import pytest

from wordkeep.infrastructure.runtime import memory

GIB = 1024**3


@pytest.mark.parametrize(
    ("available", "limit"),
    [(None, 1), (0, 1), (5 * GIB - 1, 1), (5 * GIB, 2), (9 * GIB, 4), (64 * GIB, 6)],
)
def test_worker_budget_respects_headroom_and_cpu_limit(available, limit):
    assert memory.worker_limit(6, available) == limit


@pytest.mark.parametrize("physical,commit", [(5, 11), (14, 5)])
def test_windows_limits_workers_by_physical_and_commit_headroom(
    monkeypatch, physical, commit
):
    def status(pointer):
        data = ctypes.cast(pointer, ctypes.POINTER(memory._MemoryStatus)).contents
        assert data.length == 64
        data.avail_phys = physical * GIB
        data.avail_page_file = commit * GIB
        return 1

    monkeypatch.setattr(memory, "sys", SimpleNamespace(platform="win32"))
    kernel32 = SimpleNamespace(GlobalMemoryStatusEx=status)
    monkeypatch.setattr(
        ctypes, "windll", SimpleNamespace(kernel32=kernel32), raising=False
    )
    assert memory.available_memory() == 5 * GIB


def test_query_failure_has_a_single_model_fallback(monkeypatch):
    def fail():
        raise OSError("Failed to query memory")

    monkeypatch.setattr(memory, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(memory, "_mac_available", fail)
    assert memory.worker_limit(10, memory.available_memory()) == 1


def test_native_allocation_errors():
    windows_error = OSError("页面文件太小")
    windows_error.winerror = 1455
    for error in (
        windows_error,
        OSError(errno.ENOMEM, "failed"),
        MemoryError(),
        RuntimeError("bad allocation"),
        RuntimeError("std::bad_alloc"),
    ):
        assert memory.is_allocation_error(error)
    assert not memory.is_allocation_error(OSError("cannot open file"))
    assert not memory.is_allocation_error(RuntimeError("model is invalid"))
