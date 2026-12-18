"""用真实模型、临时用户目录和跨年记录串联工作区状态变化。"""

import pytest

from wordkeep.application.imports import read_records
from wordkeep.application.layout import SavedLayout, WorkspaceStore
from wordkeep.application.preferences import Preferences
from wordkeep.application.wordlists import save_edits
from wordkeep.application.workspace import open_workspace
from wordkeep.domain.cloud import CloudSettings, Layout
from wordkeep.domain.wordlists import Membership
from wordkeep.engines.analysis import AnalysisRunner, HanLPAnnotator
from wordkeep.engines.cloud import generate_wordcloud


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
    work = open_workspace(prefs)
    work.load_records(source, read_records(source))
    work.set_period("month", "3")
    runner = AnalysisRunner(HanLPAnnotator, workers=1)

    def analyze():
        request = work.request()
        inputs = request.inputs
        result = runner.analyze(
            request.posts,
            config=inputs.config,
            word_lists=inputs.lists.words,
            batch_size=inputs.batch_size,
        )
        return work.accept_analysis(request, result)

    analyze()
    assert work.current_analysis.frequencies["咖啡"] == 2
    annual = work.request(annual=True)
    assert work.lookup(annual) is work.current_analysis
    work.accept_analysis(annual, work.lookup(annual))
    work.set_layout(Layout(CloudSettings(font_path, 640, 320)))
    image = generate_wordcloud(
        work.current_analysis.frequencies, work.layout.config(), seed=5
    )
    work.accept_output(work.revision, image)
    assert work.export_png == image.png
    work.edits.stage(["咖啡"], Membership.STOPWORDS)
    save_edits(work, prefs)
    assert work.export_png is None and work.previous.result is image
    assert work.review_result is None and work.lookup(work.request()) is None
    diff = analyze()
    assert diff.removed == {"咖啡"} and work.current_analysis.frequencies["朋友"] == 2
    WorkspaceStore(prefs.profile).save(SavedLayout.capture(work))
    other = open_workspace(Preferences(prefs.profile))
    assert other.layout == work.layout and other.inputs == work.inputs
    assert other.timeline is None and other.previous is None
