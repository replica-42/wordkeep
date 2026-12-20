"""用可控的完成顺序检查蒙版预览的调度、缓存和界面交接。"""

from functools import partial
from multiprocessing import Pipe, active_children
from os import getpid
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

import pytest
from PySide6.QtGui import QImage

from tests.qt.scenario import WindowCase
from wordkeep.application import Status
from wordkeep.application.cloud import MaskLayoutCache
from wordkeep.domain.cloud import TextMaskSettings


def _hold_layout(channel, *args, **kwargs):
    """让真实子进程报告已进入排版，之后只能通过取消或关闭测试管道退出。"""
    with channel:
        channel.send(getpid())
        channel.recv()


def _mask(ui, text):
    """从当前工作台取字体，生成与桌面和 MCP 相同的文字轮廓。"""
    api = ui.work.api
    return api.preview_mask(
        TextMaskSettings(text, Path(api.snapshot().layout.font), 480, 300, bold=True)
    )


def _await(release):
    """只用事件控制先后顺序，超时用于中止失败用例。"""
    if not release.wait(30):
        raise TimeoutError("等待测试释放后台任务")


class MaskPreviews(WindowCase):
    """从工作台命令和窗口观察预览交接。"""

    def test_latest_mask_and_palette_win(self):
        """先后请求甲乙丙甲，乙失败、首次甲最后返回，只有末次甲能提交。"""
        with self.window() as ui:
            api, studio = ui.work.api, ui.work.studio
            first, second, skipped = [_mask(ui, word) for word in "甲乙丙"]
            starts, paints = [], []
            release = [Event(), Event()]

            def prepare(key, stop):
                index = len(starts)
                starts.append((key[0], stop))
                if index < 2:
                    _await(release[index])
                if index == 1:
                    raise ValueError("旧请求失败")
                renderer = Mock()
                renderer.png.side_effect = lambda color: (
                    paints.append((index, color)) or key[0]
                )
                cache = MaskLayoutCache()
                cache.get_or_create(*key, lambda: renderer)
                return cache

            with patch.object(MaskLayoutCache, "prepare", side_effect=prepare):
                try:
                    api.set_mask(first)
                    ui.wait(lambda: len(starts) == 1, "第一次排版开始")
                    api.set_mask(second)
                    ui.wait(lambda: len(starts) == 2, "旧任务回收期间启动新排版")
                    assert starts[0][1].is_set()
                    api.set_mask(skipped)
                    api.set_mask(first)
                    assert starts[1][1].is_set()
                    api.set_layout("colormap", "plasma")
                    api.set_layout("colormap", "viridis")
                    assert studio.cloud["maskPreviewPending"]
                    assert not studio.cloud["maskPreview"]
                    assert studio.cloud["maskImage"]
                    release[1].set()
                    ui.ready()
                    assert not studio.previews.drained
                    assert [data for data, _ in starts] == [
                        first.data,
                        second.data,
                        first.data,
                    ]
                    assert paints == [(2, "viridis")]
                    url = studio.cloud["maskPreview"]
                    assert url and not studio.cloud["maskPreviewPending"]
                    assert ui.work.images.frames["example"] == QImage.fromData(
                        first.data
                    )
                finally:
                    for event in release:
                        event.set()
                ui.wait(lambda: studio.previews.drained, "所有旧预览已回收")
                assert studio.cloud["maskPreview"] == url
                api.set_layout("colormap", "ocean")
                ui.ready()
                assert paints == [(2, "viridis"), (2, "ocean")]
                assert len(starts) == 3

    def test_clear_cache_and_remove_during_preview(self):
        """清理后的迟到结果不能填回缓存，移除后的迟到结果不能恢复图片。"""
        with self.window() as ui:
            api, studio = ui.work.api, ui.work.studio
            mask = _mask(ui, "山")
            started, release = Event(), Event()

            def prepare(key, stop):
                started.set()
                _await(release)
                renderer = Mock()
                renderer.png.return_value = mask.data
                cache = MaskLayoutCache()
                cache.get_or_create(*key, lambda: renderer)
                return cache

            with patch.object(MaskLayoutCache, "prepare", side_effect=prepare) as build:
                for clear in (True, False):
                    started.clear()
                    release.clear()
                    try:
                        if clear:
                            api.set_mask(mask)
                        else:
                            api.set_layout("colormap", "viridis")
                        ui.wait(started.is_set, "等待新的排版")
                        if clear:
                            studio.clear_cache()
                        else:
                            studio.removeMask()
                        assert studio.idle and not studio.cloud["maskPreviewPending"]
                    finally:
                        release.set()
                    ui.wait(lambda: studio.previews.drained, "回收已撤销的排版")
                    assert not studio.cloud["maskPreview"]
                    assert bool(studio.cloud["maskImage"]) == clear
                assert build.call_count == 2

    def test_palette_changes_keep_one_layout_and_drop_stale_paint(self):
        """换色完成前连续切换调色盘，保留字形，只显示最终颜色。"""
        with self.window() as ui:
            api, studio = ui.work.api, ui.work.studio
            mask = _mask(ui, "水")
            api.set_mask(mask)
            ui.ready()
            assert studio.cloud["maskPreview"]
            started, release = Event(), Event()
            colors = []
            paint = MaskLayoutCache.png

            def held_paint(cache, color):
                colors.append(color)
                if len(colors) == 1:
                    started.set()
                    _await(release)
                return paint(cache, color)

            images = []

            def remember():
                if url := studio.cloud["maskPreview"]:
                    images.append(url)

            studio.cloudChanged.connect(remember)
            try:
                with (
                    patch.object(MaskLayoutCache, "png", held_paint),
                    patch.object(MaskLayoutCache, "prepare") as prepare,
                ):
                    try:
                        api.set_layout("colormap", "viridis")
                        ui.wait(started.is_set, "第一次换色已开始")
                        api.set_layout("colormap", "plasma")
                        api.set_layout("colormap", "magma")
                        assert studio.cloud["maskPreviewPending"]
                    finally:
                        release.set()
                    ui.ready()
                    prepare.assert_not_called()
                    assert colors == ["viridis", "magma"]
                    assert images == [studio.cloud["maskPreview"]]
                    assert not studio.cloud["maskPreviewPending"]
            finally:
                studio.cloudChanged.disconnect(remember)

    def hold_sample(self, ui, mask):
        """挂起一次真实排版，返回其进程号。"""
        parent, child = Pipe()
        self.enterContext(parent)
        with (
            child,
            patch(
                "wordkeep.application.cloud.preview._sample_preview",
                partial(_hold_layout, child),
            ),
        ):
            ui.work.api.set_mask(mask)
            ui.wait(parent.poll, "示例子进程开始排版", timeout=30)
            return parent.recv()

    def test_close_reaps_preview_process(self):
        """关窗等待已启动的预览退出，释放工作进程后才销毁窗口。"""
        with self.window() as ui:
            pid = self.hold_sample(ui, _mask(ui, "云"))
            self.assertIn(pid, {p.pid for p in active_children()})
            ui.window.close()
            ui.wait(
                lambda: not ui.desktop.window or not ui.window.isVisible(), "关闭窗口"
            )
            self.assertNotIn(pid, {p.pid for p in active_children()})

    @pytest.mark.integration
    @pytest.mark.usefixtures("model_home")
    def test_generate_preempts_sample_and_cancel_restores_it(self):
        """工作台发起正式生成后终止示例。取消后重新预览，再生成时只显示成品。"""
        with self.window() as ui:
            api, studio = ui.work.api, ui.work.studio
            api.import_files([self.source])
            ui.ready()
            api.analyze()
            ui.ready()
            pid = self.hold_sample(ui, _mask(ui, "拾言"))
            parent, child = Pipe()
            with (
                parent,
                child,
                patch(
                    "wordkeep.application.cloud.runner.generate_wordcloud",
                    partial(_hold_layout, child),
                ),
            ):
                op = api.generate_cloud()
                ui.wait(parent.poll, "正式生成已启动", timeout=30)
                parent.recv()
                ui.wait(lambda: studio.previews.drained, "示例子进程退出")
                self.assertNotIn(pid, {p.pid for p in active_children()})
                assert not studio.cloud["maskPreviewPending"]
                assert not studio.cloud["maskPreview"]
                ui.click("cancelJob")
                ui.ready()
            assert op.status == Status.CANCELLED
            assert studio.cloud["maskPreview"] and not studio.cloud["image"]
            self.generate(ui)
            assert studio.cloud["image"] and not studio.cloud["maskPreview"]
