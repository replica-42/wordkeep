"""验证工作区使用真实成图和磁盘词表时的有效性。"""

import pytest

from wordkeep.application.preferences import Preferences
from wordkeep.application.wordlist_store import WordListChanged
from wordkeep.application.wordlists import WordListEditor, save_edits
from wordkeep.application.workspace import open_workspace
from wordkeep.domain.analysis import StaleReason
from wordkeep.domain.articles import pasted
from wordkeep.domain.cloud import CloudSettings, Layout
from wordkeep.domain.wordlists import Membership
from wordkeep.engines.analysis import AnalysisResult, Term
from wordkeep.engines.cloud import generate_wordcloud


@pytest.mark.parametrize("conflict", [False, True])
def test_save_or_external_conflict_invalidates_export(tmp_path, font_path, conflict):
    preferences = Preferences(tmp_path)
    work = open_workspace(preferences)
    work.append_articles((pasted("标题", "walk walk"),))
    result = AnalysisResult((Term("walk", 2, 1, frozenset(), ()),), 1, 1)
    work.accept_analysis(work.request(), result)
    work.set_layout(Layout(CloudSettings(font_path, 300, 200)))
    image = generate_wordcloud(result.frequencies, work.layout.config(), seed=1)
    work.accept_output(work.revision, image)
    assert work.export_png == image.png
    work.edits.stage(["walk"], Membership.STOPWORDS)
    if conflict:
        preferences.word_lists.files.dictionary.write_bytes(b"run\n")
        with pytest.raises(WordListChanged):
            save_edits(work, preferences)
        assert work.edits.pending == {"walk": Membership.STOPWORDS}
        assert not preferences.word_lists.files.stopwords.read_bytes()
    else:
        save_edits(work, preferences)
        assert not work.edits.pending
    assert work.stale_reason == StaleReason.WORD_LISTS
    assert work.previous.result is image and work.export_png is None
    assert work.lookup(work.request()) is None
    assert work.inputs.lists == preferences.word_lists.read()


def test_editor_draft_does_not_invalidate_results_until_saved(tmp_path):
    prefs = Preferences(tmp_path)
    work = open_workspace(prefs)
    work.replace_articles((pasted("", "词语"),))
    result = AnalysisResult((), 1, 1)
    work.accept_analysis(work.request(), result)
    editor = WordListEditor(work, prefs, Membership.DICTIONARY)
    editor.text = "词语\n"
    assert work.current_analysis is result
    assert editor.save() is not None
    assert work.stale_reason == StaleReason.WORD_LISTS
    assert work.inputs.lists.words.dictionary == {"词语"}


def test_resource_defaults_preserve_manual_choices(tmp_path, font_path):
    from wordkeep.application.workspace import apply_resources
    from wordkeep.infrastructure.system import SystemFont

    work = open_workspace(Preferences(tmp_path))
    fonts = (
        SystemFont("Other", tmp_path / "unrelated"),
        SystemFont("PingFang SC", font_path),
    )
    apply_resources(work, fonts, ("summer", "ocean"))
    assert work.mask_defaults().text == "拾言"
    assert work.mask_defaults().font_path == font_path
    assert work.layout.settings.colormap == "ocean"
    custom = tmp_path / "custom.ttf"
    work.set_layout(Layout(CloudSettings(custom, 340, 510)))
    apply_resources(work, fonts, ("summer",))
    assert work.layout.settings == CloudSettings(custom, 340, 510, colormap="summer")
    assert work.mask_defaults().height == 510


def test_configuration_changed_before_edit_confirmation(tmp_path):
    preferences = Preferences(tmp_path)
    work = open_workspace(preferences)
    work.append_articles((pasted("", "散步"),))
    work.accept_analysis(work.request(), AnalysisResult((), 1, 1))
    work.edits.stage("散步", Membership.DICTIONARY)
    preferences.set_analysis(64, 3)
    with pytest.raises(ValueError, match="分析设置已更新"):
        save_edits(work, preferences)
    assert work.stale_reason == StaleReason.SETTINGS
    assert work.edits.pending == {"散步": Membership.DICTIONARY}
    with pytest.raises(ValueError, match="分析设置已更新"):
        save_edits(work, preferences)
    assert not preferences.word_lists.files.dictionary.read_bytes()
    work.accept_analysis(work.request(), AnalysisResult((), 1, 1))
    assert save_edits(work, preferences).words.dictionary == {"散步"}
