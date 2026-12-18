"""验证当前成图、上次成图和可导出性的状态切换。"""

from dataclasses import replace
from pathlib import Path

import pytest

from wordkeep.application.workspace import render_mask
from wordkeep.domain.analysis import AnalysisInputs
from wordkeep.domain.articles import pasted
from wordkeep.domain.cloud import (
    CloudSettings,
    Layout,
    Mask,
    OutputStatus,
    TextMaskSettings,
)
from wordkeep.domain.wordlists import WordListSnapshot
from wordkeep.engines.cloud import generate_wordcloud, recolor_wordcloud


def draw(work):
    layout = work.layout
    version = work.revision
    output = generate_wordcloud(
        work.current_analysis.frequencies, layout.config(), seed=5
    )
    work.accept_output(version, output)
    return output


@pytest.fixture
def ready(work, result, font_path):
    work.replace_articles((pasted("文章", "walk"),))
    work.accept_analysis(work.request(), result)
    work.set_layout(Layout(CloudSettings(font_path, 360, 180)))
    draw(work)
    return work


def test_restore_layout_and_scale_reenables_export(ready):
    work = ready
    layout = work.layout
    image = work.export_png
    before = work.revision
    work.set_layout(layout)
    assert work.revision == before
    work.set_layout(Layout(replace(layout.settings, scale=2.0)))
    assert work.output_status == OutputStatus.SCALE and work.export_png is None
    assert work.previous.result.png == image and not work.can_recolor
    work.set_layout(Layout(replace(layout.settings, scale=2, max_words=80)))
    assert work.output_status == OutputStatus.LAYOUT and not work.can_recolor
    work.set_layout(layout)
    assert work.export_png == image and work.previous is None
    assert work.revision.layout == before.layout + 3
    assert work.revision.image == before.image
    with pytest.raises(ValueError):
        work.accept_output(before, work.output.result)


def test_recolor_and_stale_mask_version(ready):
    work = ready
    first = work.output.result
    work.set_layout(Layout(replace(work.layout.settings, colormap="summer")))
    assert work.can_recolor and work.export_png is None
    version = work.revision
    colored = recolor_wordcloud(first.layout, "summer")
    work.accept_output(version, colored)
    assert work.export_png == colored.png and colored.png != first.png
    assert work.output.result.layout is first.layout
    assert work.revision.image == version.image + 1
    version = work.revision
    work.set_layout(replace(work.layout, mask=Mask("图", 300, 175, first.png)))
    assert work.output_status == OutputStatus.LAYOUT and not work.can_recolor
    with pytest.raises(ValueError):
        work.accept_output(version, colored)
    assert work.previous.result is colored


def test_stale_inputs_preserve_previous_until_next_render(ready, result):
    work = ready
    first = work.output
    work.configure(AnalysisInputs(lists=WordListSnapshot("朋友")))
    assert work.output_status == OutputStatus.ANALYSIS
    assert work.export_png is None and work.previous is first
    work.accept_analysis(work.request(), result)
    assert work.output is None and work.previous is first
    work.accept_analysis(work.request(), result)
    assert work.previous is first
    draw(work)
    assert work.previous is None
    item = work.articles[0]
    work.append_articles((pasted("新标题", "walk", item),))
    assert work.export_png and not work.previous
    work.append_articles((pasted("新标题", "另一段", item),))
    assert work.export_png is None and work.previous
    work.replace_articles((item,))
    assert work.previous is work.output is None


def test_restore_analysis_period_allows_original_picture(
    work, result, records, font_path
):
    work.load_records(Path("records.jsonl"), records)
    work.set_period("month", "3")
    work.accept_analysis(work.request(), result)
    work.set_layout(Layout(CloudSettings(font_path, 360, 180)))
    output = draw(work)
    work.clear_period()
    assert work.output_status == OutputStatus.ANALYSIS and work.export_png is None
    work.set_period("month", "3")
    assert work.export_png == output.png


def test_mask_overrides_canvas_and_text_uses_alpha(ready, font_path):
    work = ready
    layout = work.layout
    mask = render_mask(
        TextMaskSettings("WK", font_path, 400, 200, bold=True, italic=True)
    )
    work.set_layout(Layout(layout.settings, mask))
    assert (
        work.layout.canvas == (400, 200)
        and work.layout.config().background_color is None
    )
    assert [g.text for g in mask.glyphs] == ["W", "K"]
    work.set_layout(Layout(layout.settings, Mask("图", 400, 200, mask.data)))
    assert work.layout.config().background_color == "white"
    work.set_layout(layout)
    assert work.layout.canvas == (360, 180) and work.export_png
