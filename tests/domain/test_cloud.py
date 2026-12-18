"""验证成图失效、固定布局换色与版本校验。"""

from dataclasses import replace
from pathlib import Path

import pytest

from wordkeep.application.cloud import render_mask
from wordkeep.domain.analysis import AnalysisInputs
from wordkeep.domain.cloud import (
    CloudSettings,
    Layout,
    Mask,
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
def ready(work, result, font_path, make_article):
    work.replace_articles((make_article("walk"),))
    work.accept_analysis(work.request(), result)
    work.set_layout(Layout(CloudSettings(font_path, 360, 180)))
    draw(work)
    return work


def test_layout_and_scale_changes_require_a_new_render(ready):
    work = ready
    layout = work.layout
    output = work.output
    before = work.revision
    work.set_layout(layout)
    assert work.revision == before and work.output is output
    work.set_layout(Layout(replace(layout.settings, scale=2.0)))
    assert work.output is work.export_png is None
    work.set_layout(Layout(replace(layout.settings, scale=2, max_words=80)))
    work.set_layout(layout)
    assert work.export_png is None
    assert work.revision.layout == before.layout + 3
    assert work.revision.image == before.image + 1
    with pytest.raises(ValueError):
        work.accept_output(before, output)
    new = draw(work)
    assert work.export_png == new.png


def test_recolor_and_stale_mask_version(ready):
    work = ready
    first = work.output
    work.set_layout(Layout(replace(work.layout.settings, colormap="summer")))
    assert work.output is work.export_png is None
    version = work.revision
    colored = recolor_wordcloud(first.layout, "summer")
    work.accept_output(version, colored)
    assert work.export_png == colored.png and colored.png != first.png
    assert work.output.layout is first.layout
    assert work.revision.image == version.image + 1
    version = work.revision
    work.set_layout(replace(work.layout, mask=Mask("图", 300, 175, first.png)))
    assert work.output is None
    with pytest.raises(ValueError):
        work.accept_output(version, colored)
    assert work.export_png is None


def test_input_changes_and_reanalysis_clear_output(ready, result, make_article):
    work = ready
    work.configure(AnalysisInputs(lists=WordListSnapshot("朋友")))
    assert work.current_analysis is work.output is work.export_png is None
    work.accept_analysis(work.request(), result)
    draw(work)
    work.accept_analysis(work.request(), result)
    assert work.output is None
    draw(work)
    item = work.articles[0]
    work.append_articles((make_article("另一段", "另一篇.txt"),))
    assert work.output is work.export_png is None
    work.replace_articles((item,))
    assert work.output is None


def test_period_changes_keep_cache_only(work, result, records, font_path):
    work.load_records(Path("records.jsonl"), records)
    work.set_period("month", "3")
    work.accept_analysis(work.request(), result)
    work.set_layout(Layout(CloudSettings(font_path, 360, 180)))
    output = draw(work)
    period = work.timeline.period
    work.set_dates(period.start, period.end)
    assert work.output is output and work.current_analysis is result
    work.set_period("month", "3")
    work.clear_period()
    assert work.current_analysis is work.output is work.export_png is None
    work.set_period("month", "3")
    assert work.current_analysis is work.output is None
    assert work.lookup(work.request()) is result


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
    assert work.layout.canvas == (360, 180) and work.export_png is None
