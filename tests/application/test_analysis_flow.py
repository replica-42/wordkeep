"""用真实模型从工作台入口串联跨年导入、重算、换色和导出。"""

import pytest

from wordkeep.application import Preferences, Reason, Status, WorkbenchAPI
from wordkeep.domain.wordlists import Membership


@pytest.mark.integration
def test_record_analysis_cache_reanalysis_and_reopen(tmp_path, model_home, font_path):
    source = tmp_path / "日记.ndjson"
    source.write_text(
        '{"create_at":"2024-03-01T19:39+08:00","content":"今天和朋友一起读书，在图书馆喝咖啡。"}\n'
        '{"created_at":"2024-03-21","text":"和朋友喝咖啡。"}\n'
        '{"created_at":"2023-11-22","text":"散步。"}\n',
        encoding="utf-8",
    )
    prefs = Preferences(tmp_path / "profile")
    api = WorkbenchAPI(prefs)
    work = api.workspace
    try:
        assert api.import_files([source]).status == Status.SUCCEEDED
        assert api.set_period("month", "3").done
        assert api.analyze().status == Status.SUCCEEDED
        assert api.terms("咖啡")[0].occurrences == 2
        coffee = next(t for t in work.current_analysis.terms if t.text == "咖啡")
        assert coffee.examples == coffee.example_post_ids == ()
        assert len(coffee.post_ids) == coffee.document_count == 2
        assert api.analyze_year().task_id is None
        assert work.review_result is work.current_analysis
        assert len(work.timeline.review.excerpts(coffee)) == 2
        for key, value in (("font", str(font_path)), ("width", 640), ("height", 320)):
            assert api.set_layout(key, value).status == Status.SUCCEEDED
        assert api.generate_cloud().status == Status.SUCCEEDED
        image = work.output
        assert work.export_png == image.png
        old = api.revision
        assert (
            api.set_word_membership("咖啡", Membership.STOPWORDS).status
            == Status.SUCCEEDED
        )
        assert work.export_png is work.output is work.current_analysis is None
        assert (
            api.export_png(tmp_path / "旧图.png", expected=old).reason
            == Reason.REVISION_CHANGED
        )
        assert work.review_result is None and work.lookup(work.request()) is None
        assert api.analyze().status == Status.SUCCEEDED
        assert not api.terms("咖啡")
        assert api.terms("朋友")[0].occurrences == 2
        assert api.generate_cloud().status == Status.SUCCEEDED
        original = work.output
        revision = api.revision
        target = tmp_path / "成图.png"
        assert (
            api.export_png(target.with_suffix(""), expected=revision).status
            == Status.SUCCEEDED
        )
        assert target.read_bytes() == original.png
        assert api.set_layout("colormap", "viridis").status == Status.SUCCEEDED
        assert work.output.layout == original.layout
        assert (
            api.export_png(target, expected=revision).reason == Reason.REVISION_CHANGED
        )
        assert target.read_bytes() == original.png
        assert api.export_png(target, expected=api.revision).status == Status.SUCCEEDED
        assert target.read_bytes() == work.export_png != original.png
    finally:
        api.shutdown()
    other = WorkbenchAPI(Preferences(prefs.profile))
    assert (
        other.workspace.layout == work.layout and other.workspace.inputs == work.inputs
    )
    assert other.workspace.timeline is None and other.workspace.output is None
    other.shutdown()
