"""验证蒙版预览的尺寸限制、布局复用和字体选择。"""

import logging
import os
from concurrent.futures import CancelledError, ThreadPoolExecutor
from io import BytesIO
from multiprocessing import active_children, parent_process
from threading import Event
from unittest.mock import Mock, patch

import numpy as np
import pytest
from PIL import Image

from wordkeep.application.cloud import MaskLayoutCache
from wordkeep.application.cloud import preview as mask_preview
from wordkeep.application.cloud.sample_process import prepare_in_process
from wordkeep.engines.cloud import generate_text_mask
from wordkeep.engines.cloud.images import decode_mask


def test_preview_cache_is_local_to_the_workbench():
    first, second = MaskLayoutCache(), MaskLayoutCache()
    build = Mock(side_effect=[None, object()])
    assert first.get_or_create(b"mask", None, (), build) is None
    assert first.get_or_create(b"mask", None, (), build) is None
    assert second.get_or_create(b"mask", None, (), build) is not None
    assert build.call_count == 2


def _crash_sample():
    """模拟子进程在发送布局前退出。"""
    if parent_process() is None:
        raise AssertionError("预览排版需要在独立进程内运行")
    os._exit(1)


def test_cancel_before_launch_and_reap_after_worker_failure():
    """启动前取消、异常退出及下一次正常执行都要回收资源。"""
    existing = set(active_children())
    stop = Event()
    stop.set()
    with pytest.raises(CancelledError):
        prepare_in_process(_crash_sample, stop)
    with pytest.raises(RuntimeError, match="排版进程意外退出"):
        prepare_in_process(_crash_sample, Event())
    cache = MaskLayoutCache.prepare((b"mask", None, ()), Event())
    assert cache.png("ocean") is None
    assert not set(active_children()) - existing


def test_late_layout_cannot_replace_newer_cache_or_restore_cleared_cache():
    """同步调用在锁外排版，先返回的新布局与之后的清理都优先于旧结果。"""
    cache = MaskLayoutCache()
    started, release = Event(), Event()

    def hold():
        started.set()
        if not release.wait(20):
            raise TimeoutError("等待允许旧排版完成")
        return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        for clear in (False, True):
            started.clear()
            release.clear()
            future = pool.submit(cache.get_or_create, b"old", None, (), hold)
            try:
                assert started.wait(10)
                if clear:
                    cache.clear()
                else:
                    new = pool.submit(cache.get_or_create, b"new", None, (), object)
                    assert new.result(timeout=10) is not None
            finally:
                release.set()
            future.result(timeout=10)
            assert not cache.matches((b"old", None, ()))
            assert cache.matches((b"new", None, ())) == (not clear)


def test_mask_sample_recolors_one_bounded_layout(font_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(mask_preview, "covering_font", lambda paths, chars: font_path)
    data = generate_text_mask("WK", font_path, 1600, 960, bold=True).png
    layout = Mock(wraps=mask_preview.layout_mask)
    monkeypatch.setattr(mask_preview, "layout_mask", layout)
    cache = MaskLayoutCache()

    def preview(palette, mask=data):
        return mask_preview.preview_mask(mask, font_path, (), palette, cache=cache)

    with (
        patch.object(mask_preview, "process_time", side_effect=[2.0, 2.75]),
        patch.object(mask_preview, "thread_time", side_effect=[1.0, 1.5]),
    ):
        first = preview("ocean")
    assert "缓存未命中" in caplog.text
    assert "字体检查=" in caplog.text and "排版=" in caplog.text
    assert "进程CPU=750.0ms 线程CPU=500.0ms" in caplog.text
    assert "字体加载=" in caplog.text and "字形绘制=" in caplog.text
    assert str(font_path) not in caplog.text
    caplog.clear()
    changed = preview("viridis")
    assert "缓存命中" in caplog.text
    assert "着色绘制=" in caplog.text and "PNG编码=" in caplog.text
    assert "排版=" not in caplog.text and "字体加载=" not in caplog.text
    assert "线程CPU=" not in caplog.text
    assert first and changed and first != changed
    assert preview("ocean") == first
    layout.assert_called_once()
    with Image.open(BytesIO(first)) as image, Image.open(BytesIO(changed)) as recolored:
        assert image.size == (768, 461)
        assert image.mode == recolored.mode == "RGBA"
        allowed = np.any(decode_mask(data, max_side=768) != 255, axis=-1)
        alpha = np.asarray(image.getchannel("A"))
        assert np.array_equal(alpha, np.asarray(recolored.getchannel("A")))
        assert not alpha[~allowed].any()
        assert (alpha[allowed] != 0).mean() > 0.25
    assert preview("ocean", b"bad image") is None
    assert layout.call_count == 2
    cache.clear()
    assert preview("ocean") == first
    assert layout.call_count == 3
    assert mask_preview.preview_mask(data, None, (), "ocean", cache=cache) == first
    assert layout.call_count == 4


def test_missing_sample_font_never_starts_placement(monkeypatch):
    layout = Mock()
    monkeypatch.setattr(mask_preview, "layout_mask", layout)
    assert (
        mask_preview.preview_mask(b"mask", None, (), "ocean", cache=MaskLayoutCache())
        is None
    )
    layout.assert_not_called()
