"""验证文件导入、来源确认、追加和移除。"""

from zipfile import ZipFile

from wordkeep.application import (
    Reason,
    Status,
)
from wordkeep.domain.sources import ImportKind
from wordkeep.domain.wordlists import Membership


def test_import_review_and_replacement_use_their_own_task_ids(
    api, source, tmp_path, control
):
    paths = [tmp_path / "one.txt", tmp_path / "two.md"]
    for index, path in enumerate(paths):
        path.write_text(f"walk books {index}", encoding="utf-8")
    batch = control.finish(api.import_files(paths), Status.WAITING)
    assert batch.reason == Reason.IMPORT_REVIEW
    assert api.snapshot().task.id == batch.task_id
    assert (
        api.analyze().reason == api.import_files(paths).reason == Reason.IMPORT_REVIEW
    )
    assert api.accept_import([]).reason == Reason.INVALID_ARGUMENT
    assert api.accept_import(task_id=batch.task_id) is batch
    assert batch.status == Status.SUCCEEDED and api.snapshot().scope_count == 2
    control.finish(api.analyze())
    control.finish(api.set_word_membership(["walk"], Membership.DICTIONARY))
    before = api.snapshot()
    assert api.preferences.word_lists.read().words.dictionary == {"walk"}
    for accepted in (False, True):
        request = control.finish(api.import_files([source]), Status.WAITING)
        assert request.reason == Reason.CONFIRM_REPLACE
        assert (
            api.confirm_replace(True, task_id=batch.task_id).reason
            == Reason.INVALID_ARGUMENT
        )
        assert api.confirm_replace(accepted, task_id=request.task_id) is request
        if accepted:
            assert request.status == Status.SUCCEEDED
            assert api.snapshot().source == "records"
            assert api.snapshot().task is None
        else:
            assert request.status == Status.CANCELLED
            assert api.snapshot() == before


def test_cancel_append_and_reject_stale_replacement(api, tmp_path, control, source):
    path = tmp_path / "one.txt"
    path.write_text("walk books", encoding="utf-8")
    control.finish(api.import_files([path]))
    path.write_text("walk books books", encoding="utf-8")
    request = control.finish(api.import_files([path], append=True), Status.WAITING)
    assert not api.import_review.batch.selected
    assert api.import_review.batch.rows[0].kind == ImportKind.EXISTING
    assert api.accept_import([0]).reason == Reason.INVALID_ARGUMENT
    assert api.cancel_import() is request
    assert api.workspace.documents[0].post.text == "walk books"
    request = control.finish(api.import_files([source]), Status.WAITING)
    api.workspace.replace_documents(())
    assert api.confirm_replace(True) is request
    assert (
        request.status == Status.BLOCKED and request.reason == Reason.REVISION_CHANGED
    )
    assert api.snapshot().source == "empty" and api.snapshot().task is None


def test_failed_or_declined_import_preserves_source(
    analyzed, control, tmp_path, source
):
    api = analyzed
    previous = api.revision
    path = tmp_path / "note.txt"
    path.write_text("walk", encoding="utf-8")
    request = control.finish(api.import_files([path]), Status.WAITING)
    assert api.cancel_import() is request and request.status == Status.CANCELLED
    assert api.import_files([path, source]).status == Status.FAILED
    missing = control.finish(
        api.import_files([tmp_path / "missing.jsonl"]), Status.FAILED
    )
    assert missing.error == api.snapshot().error
    assert api.revision == previous and len(api.terms()) == 2
    control.finish(api.import_files([source]))
    assert api.revision.source > previous.source and not api.terms()
    assert api.export_png(path, expected=previous).reason == Reason.REVISION_CHANGED
    assert path.read_bytes() == b"walk"


def test_save_before_switching_source_and_cancel_stale_review(
    loaded, control, tmp_path
):
    api = loaded
    control.finish(api.analyze())
    control.finish(api.set_word_membership(["walk"], Membership.STOPWORDS))
    file = tmp_path / "随笔.txt"
    file.write_text("读书", encoding="utf-8")
    change = control.finish(api.import_files([file]), Status.WAITING)
    assert api.accept_import() is change
    assert change.status == Status.SUCCEEDED
    assert api.preferences.word_lists.read().words.stopwords == {"walk"}
    assert api.workspace.documents[0].post.text == "读书"
    awaiting = control.finish(api.import_files([file]), Status.WAITING)
    api.workspace.replace_documents(())
    assert api.accept_import() is awaiting
    assert awaiting.reason == Reason.REVISION_CHANGED
    assert api.snapshot().source == "empty"


def test_cancel_before_article_scan_and_shutdown_during_review(api, control, tmp_path):
    path = tmp_path / "材料.zip"
    with ZipFile(path, "w") as folder:
        folder.writestr("下旬/手记.txt", "山谷")
    op = api.import_files([path])
    assert api.cancel(op.task_id) is op
    control.finish(op, Status.CANCELLED)
    assert api.import_review is None
    review = control.finish(api.import_files([path]), Status.WAITING)
    api.shutdown()
    assert review.status == Status.CANCELLED and api.import_review is None
    assert api.snapshot().source == "empty"


def test_file_append_remove_and_reimport(api, control, runner, tmp_path):
    first = tmp_path / "随笔.txt"
    second = tmp_path / "日记.txt"
    first.write_text("walk walk", encoding="utf-8")
    second.write_text("books books", encoding="utf-8")
    control.finish(api.import_files([first]))
    assert api.snapshot().task is None
    runner.analyze.assert_not_called()
    control.finish(api.analyze())
    initial = api.workspace.documents[0]
    before = api.revision
    first.write_text("新版正文", encoding="utf-8")
    review = control.finish(
        api.import_files([first, second], append=True), Status.WAITING
    )
    assert api.import_review.batch.selected == {1}
    assert api.accept_import([0, 1]).reason == Reason.INVALID_ARGUMENT
    assert api.revision == before and api.terms()
    assert api.accept_import() is review
    assert review.status == Status.SUCCEEDED
    original, added = api.workspace.documents
    assert original is initial and original.post.text == "walk walk"
    assert not api.terms() and added.post.text == "books books"
    control.finish(api.remove_article(original.post.id))
    assert api.workspace.documents == (added,)
    assert first.read_text(encoding="utf-8") == "新版正文"
    assert api.remove_article(original.post.id).reason == Reason.INVALID_ARGUMENT
    control.finish(api.import_files([first], append=True))
    assert api.workspace.documents[0] is added
    assert api.workspace.documents[1].post.text == "新版正文"
    assert api.workspace.documents[1].post.id != initial.post.id
    runner.analyze.assert_called_once()


def test_duplicate_skip_preserves_analysis_and_explains_original_file(
    api, control, tmp_path
):
    first = tmp_path / "随笔.txt"
    second = tmp_path / "副本.txt"
    for path in (first, second):
        path.write_text("一样的正文", encoding="utf-8")
    control.finish(api.import_files([first]))
    control.finish(api.analyze())
    before = api.snapshot()
    review = control.finish(api.import_files([second], append=True), Status.WAITING)
    row = api.import_review.batch.rows[0]
    assert row.kind == ImportKind.DUPLICATE and first.name in row.detail
    assert row.article is None and not api.import_review.batch.selected
    assert api.accept_import([0]).reason == Reason.INVALID_ARGUMENT
    assert api.cancel_import() is review
    assert api.snapshot() == before


def test_import_review_accepts_only_first_copy_and_other_new_text(
    api, control, tmp_path
):
    paths = [tmp_path / f"{i}.txt" for i in range(3)]
    for path, text in zip(paths, ("正文", "正文", "其他文章"), strict=True):
        path.write_text(text, encoding="utf-8")
    review = control.finish(api.import_files(paths), Status.WAITING)
    assert api.import_review.batch.selected == {0, 2}
    assert api.accept_import([0, 1, 2]).reason == Reason.INVALID_ARGUMENT
    assert api.accept_import() is review and review.status == Status.SUCCEEDED
    assert [a.title for a in api.workspace.documents] == ["0.txt", "2.txt"]


def test_remove_last_article_only_confirms_source(api, control, tmp_path):
    path = tmp_path / "摘录.txt"
    path.write_text("walk walk", encoding="utf-8")
    control.finish(api.import_files([path]))
    control.finish(api.analyze())
    control.finish(api.set_word_membership(["walk"], Membership.STOPWORDS))
    key = api.workspace.documents[0].post.id
    before = api.snapshot()
    prompt = api.remove_article(key)
    assert prompt.reason == Reason.CONFIRM_REPLACE
    assert api.confirm_replace(False) is prompt
    assert api.snapshot() == before
    prompt = api.remove_article(key)
    assert api.confirm_replace(True) is prompt
    assert api.preferences.word_lists.read().words.stopwords == {"walk"}
    assert prompt.status == Status.SUCCEEDED and api.snapshot().source == "empty"
    assert path.read_text(encoding="utf-8") == "walk walk"
