"""在 pytest 释放窗口夹具前收集失败现场。"""

import pytest


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """通过 yield 提供窗口时，用例异常由 pytest 接收。"""
    report = yield
    if report.when == "call" and report.failed:
        ui = getattr(item, "funcargs", {}).get("ui")
        if ui is not None:
            ui.failure(report.longreprtext)
    return report
