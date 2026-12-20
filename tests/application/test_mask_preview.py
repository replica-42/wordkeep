"""验证蒙版预览的尺寸限制、布局复用和字体选择。"""

import logging
from io import BytesIO
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from wordkeep.application.cloud import MaskLayoutCache
from wordkeep.application.cloud import preview as mask_preview
from wordkeep.engines.cloud import generate_text_mask
from wordkeep.engines.cloud.images import decode_mask


def test_preview_cache_is_local_to_the_workbench():
    first, second = MaskLayoutCache(), MaskLayoutCache()
    build = Mock(side_effect=[None, object()])
    assert first.get_or_create(b"mask", None, (), build) is None
    assert first.get_or_create(b"mask", None, (), build) is None
    assert second.get_or_create(b"mask", None, (), build) is not None
    assert build.call_count == 2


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
