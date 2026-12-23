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


def test_confirmed_import_checks_cancellation_and_source(loaded, control, tmp_path):
    """读取完成后再取消或换源，已确认的批次也要丢弃，下一次手动导入仍需确认。"""
    api = loaded
    before = api.snapshot()
    path = tmp_path / "随笔.txt"
    path.write_text("江边散步", encoding="utf-8")
    cancelled = api.import_files([path], confirmed=True)
    control.run()
    api.cancel(cancelled.task_id)
    control.deliver()
    assert cancelled.status == Status.CANCELLED and api.snapshot() == before

    stale = api.import_files([path], confirmed=True)
    control.run()
    current = api.workspace.documents[:1]
    api.workspace.replace_documents(current)
    control.deliver()
    assert stale.status == Status.BLOCKED and stale.reason == Reason.REVISION_CHANGED
    assert api.workspace.documents == current and api.confirmation is None

    manual = control.finish(api.import_files([path]), Status.WAITING)
    assert manual.reason == Reason.CONFIRM_REPLACE
    assert api.cancel_import() is manual and api.workspace.documents == current


def test_failed_or_declined_import_preserves_source(
    analyzed, control, tmp_path, source
):
    api = analyzed
    previous = api.revision
    path = tmp_path / "note.txt"
    path.write_text("walk", encoding="utf-8")
    request = control.finish(api.import_files([path]), Status.WAITING)
    assert api.cancel_import() is request and request.status == Status.CANCELLED
    mixed = control.finish(api.import_files([path, source]), Status.WAITING)
    assert api.cancel_import(mixed.task_id) is mixed
    assert api.import_files([path, tmp_path / "文件.mp4"]).status == Status.FAILED
    missing = control.finish(
        api.import_files([tmp_path / "missing.jsonl"]), Status.FAILED
    )
    assert missing.error == api.snapshot().error
    assert api.revision == previous and len(api.terms()) == 2
    control.finish(api.import_files([source]), Status.WAITING)
    control.finish(api.confirm_replace(True))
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
    assert api.confirm_replace(True) is change
    assert change.status == Status.SUCCEEDED
    assert api.preferences.word_lists.read().words.stopwords == {"walk"}
    assert api.workspace.documents[0].post.text == "读书"
    awaiting = control.finish(api.import_files([file]), Status.WAITING)
    api.workspace.replace_documents(())
    assert api.confirm_replace(True) is awaiting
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
    runner.analyze_documents.assert_not_called()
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
    control.finish(api.remove_document(original.post.id))
    assert api.workspace.documents == (added,)
    assert first.read_text(encoding="utf-8") == "新版正文"
    assert api.remove_document(original.post.id).reason == Reason.INVALID_ARGUMENT
    control.finish(api.import_files([first], append=True))
    assert api.workspace.documents[0] is added
    assert api.workspace.documents[1].post.text == "新版正文"
    assert api.workspace.documents[1].post.id != initial.post.id
    runner.analyze_documents.assert_called_once()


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
    assert not row.documents and not api.import_review.batch.selected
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
    prompt = api.remove_document(key)
    assert prompt.reason == Reason.CONFIRM_REPLACE
    assert api.confirm_replace(False) is prompt
    assert api.snapshot() == before
    prompt = api.remove_document(key)
    assert api.confirm_replace(True) is prompt
    assert api.preferences.word_lists.read().words.stopwords == {"walk"}
    assert prompt.status == Status.SUCCEEDED and api.snapshot().source == "empty"
    assert path.read_text(encoding="utf-8") == "walk walk"


def test_mixed_batch_review_groups_records_and_keeps_repeated_text(
    api, control, source, tmp_path
):
    """按文件确认，记录按行展开，日期相同的跨文件记录按选择顺序排列。"""
    other = tmp_path / "其他.ndjson"
    other.write_text(
        '{"created_at":"2026-05-01 12:00","text":"walk"}', encoding="utf-8"
    )
    note = tmp_path / "随笔.txt"
    note.write_text("walk", encoding="utf-8")
    broken = tmp_path / "错误.jsonl"
    broken.write_text("{}\n", encoding="utf-8")
    paths = [source, note, other, source, broken]
    review = control.finish(api.import_files(paths), Status.WAITING)
    batch = api.import_review.batch
    assert batch.selected == {0, 1, 2}
    assert [len(row.documents) for row in batch.rows] == [2, 1, 1, 0, 0]
    assert batch.rows[3].kind == ImportKind.EXISTING
    assert batch.rows[4].kind == ImportKind.ERROR and "第 1 行" in batch.rows[4].detail
    assert api.accept_import([0, 4]).reason == Reason.INVALID_ARGUMENT
    assert api.snapshot().source == "empty"
    assert api.accept_import() is review
    assert [d.origin.path for d in api.workspace.documents] == [
        source.resolve(),
        other.resolve(),
        source.resolve(),
        note.resolve(),
    ]
    assert api.snapshot().source == "mixed" and api.snapshot().undated_count == 1
    assert api.documents().search("walk").total == 4


def test_append_existing_lines_and_reimport_removed_record(loaded, source, control):
    """重复选择同一文件只导入新增或已移除的行，外部标识与正文可以相同。"""
    api = loaded
    control.finish(api.analyze())
    before = api.snapshot()
    old = api.documents().search().documents
    pending = control.finish(api.import_files([source], append=True), Status.WAITING)
    assert api.import_review.batch.selected == set()
    assert api.cancel_import() is pending and api.snapshot() == before
    control.finish(api.remove_document(old[0].document_id))
    with source.open("a", encoding="utf-8") as stream:
        stream.write('{"create_at":"2026-05-02","content":"walk"}\n')
    control.finish(api.import_files([source], append=True))
    items = api.documents().search().documents
    assert len(items) == 3 and items[-1] == old[1]
    assert items[1].document_id != old[0].document_id and items[1].date == old[0].date
    assert api.documents().read(old[0].document_id) is None


def test_partial_append_and_removal_respect_visible_scope(
    api, source, tmp_path, control
):
    """命中范围只剩一篇时可以直接移除，整个工作区只剩一篇时交给窗口确认。"""
    note = tmp_path / "随笔.txt"
    note.write_text("walk", encoding="utf-8")
    control.finish(api.import_files([note]))
    key = api.workspace.documents[0].post.id
    control.finish(api.import_files([source], append=True))
    control.finish(api.set_period("month", "3"))
    before = api.snapshot()
    assert api.remove_document(key).reason == Reason.INVALID_ARGUMENT
    assert api.snapshot() == before and before.scope_count == 1
    current = api.documents().search().documents[0]
    control.finish(api.remove_document(current.document_id))
    assert api.snapshot().selection is None and api.snapshot().scope_count == 2
    control.finish(api.remove_document(key))
    last = api.workspace.documents[0].post.id
    prompt = api.remove_document(last)
    assert prompt.status == Status.WAITING and api.confirm_replace(False) is prompt
    assert api.documents().read(last).text == "walk"
    api.remove_document(last)
    control.finish(api.confirm_replace(True))
    assert api.snapshot().source == "empty" and source.is_file()


def test_invalid_dates_report_the_file_and_keep_previous_analysis(
    analyzed, control, tmp_path
):
    """单文件导入失败时保留已有的原文和分析，按文件或行号指明错误。"""
    api = analyzed
    previous = api.revision
    for name, text, hint in [
        ("2025-02-29.txt", "春天", "文件名"),
        ("2024-02-29.md", "---\ndate: 2025-02-29\n---\n春天", "date"),
        (
            "日记.jsonl",
            '{"text":"看书"}\n{"create_at":"昨天","text":"上午"}',
            "第 2 行",
        ),
    ]:
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        failed = control.finish(api.import_files([path]), Status.FAILED)
        assert name in failed.error and hint in failed.error
        assert api.revision == previous and len(api.terms()) == 2


def test_remove_file_groups_archive_but_separates_same_names(api, tmp_path, control):
    """ZIP 按压缩包移除，同名的普通文件按各自的路径区分。"""
    archive = tmp_path / "旅行.zip"
    with ZipFile(archive, "w") as folder:
        folder.writestr("上旬/随笔.txt", "walk walk")
        folder.writestr("下旬/随笔.txt", "books books")
    first = tmp_path / "随笔.txt"
    second = tmp_path / "其他" / first.name
    second.parent.mkdir()
    first.write_text("morning walk", encoding="utf-8")
    second.write_text("evening walk", encoding="utf-8")
    control.finish(api.import_files([archive, first, second]), Status.WAITING)
    control.finish(api.accept_import())
    control.finish(api.analyze())
    previous = api.snapshot()
    assert api.workspace.file_counts == {archive: 2, first: 1, second: 1}
    assert api.remove_file(tmp_path / "未知.txt").reason == Reason.INVALID_ARGUMENT
    prompt = api.remove_file(archive)
    assert api.removing_file == archive
    assert api.confirm_replace(False) is prompt
    assert api.snapshot() == previous and api.removing_file is None
    request = api.remove_file(archive)
    assert (
        api.confirm_replace(True, task_id=prompt.task_id).reason
        == Reason.INVALID_ARGUMENT
    )
    control.finish(api.confirm_replace(True))
    assert request.status == Status.SUCCEEDED
    assert api.workspace.file_counts == {first: 1, second: 1}
    assert api.revision.source == previous.revision.source + 1
    assert api.terms()[0].word == "walk"
    api.remove_file(first)
    control.finish(api.confirm_replace(True))
    assert api.workspace.file_counts == {second: 1}
    assert first.exists() and second.exists() and archive.exists()


def test_remove_file_checks_source_version_and_remaining_count(api, source, control):
    """逐篇移除后按剩余篇数确认。确认期间换源时保留新版本。"""
    control.finish(api.import_files([source]))
    documents = api.workspace.documents
    control.finish(api.remove_document(documents[0].post.id))
    assert api.workspace.file_counts == {source: len(documents) - 1}
    pending = api.remove_file(source)
    api.workspace.replace_documents(documents)
    assert api.confirm_replace(True) is pending
    assert pending.reason == Reason.REVISION_CHANGED
    assert api.workspace.documents == documents
