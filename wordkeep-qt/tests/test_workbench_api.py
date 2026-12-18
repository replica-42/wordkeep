"""Exercise the workbench on its Qt thread without loading QML or the model."""

import os
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QImage
from wordcloud.wordcloud import FONT_PATH
from wordkeep_backend import AnalysisResult, Term

from wordkeep_qt.analysis import StaleReason
from wordkeep_qt.api import Action, TermCount
from wordkeep_qt.controller import Workbench
from wordkeep_qt.operations import Operation, Reason, Status
from wordkeep_qt.posts import AnalysisRange
from wordkeep_qt.settings import Preferences


class WorkbenchAPITest(TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.source = self.root / "posts.jsonl"
        self.source.write_text(
            '{"create_at":"2026-03-04 14:00","content":"walk books books"}\n'
            '{"create_at":"2026-05-01 12:00","content":"walk"}\n',
            encoding="utf-8",
        )
        self.work = Workbench(Preferences(self.root / "profile"))
        self.api = self.work.api
        self.analyze = self.enterContext(patch.object(self.work.backend, "analyze"))
        self.analyze.return_value = AnalysisResult(
            (Term("walk", 2, 2, frozenset(), ()), Term("books", 2, 1, frozenset(), ())),
            2,
            2,
        )
        self.addCleanup(self.work.shutdown)

    def finish(self, operation: Operation, status=Status.SUCCEEDED):
        if operation.status in (Status.RUNNING, Status.CANCELLING):
            loop = QEventLoop()
            operation.changed.connect(loop.quit)
            QTimer.singleShot(10_000, loop, loop.quit)
            loop.exec()
            operation.changed.disconnect(loop.quit)
        self.assertEqual(operation.status, status, operation.error or operation.reason)
        self.assertEqual(operation.done, status != Status.WAITING)

    def load(self):
        self.finish(self.api.import_files([self.source]))

    def test_target_period_and_ui_gesture(self):
        api = self.api
        self.assertEqual(api.snapshot().source, "empty")
        self.assertEqual(api.analyze().reason, Reason.NO_SOURCE)
        self.load()
        self.finish(api.set_period("month", "03"))
        march = api.snapshot()
        self.assertEqual(march.source, "records")
        self.assertEqual((march.total_count, march.scope_count), (2, 1))
        self.assertEqual(
            march.period, AnalysisRange(date(2026, 3, 1), date(2026, 3, 31))
        )
        self.finish(api.set_period("month", "3"))
        self.assertEqual(api.snapshot(), march)
        self.assertEqual(api.set_period("month", "6").reason, Reason.EMPTY_SCOPE)
        self.assertEqual(api.set_period("day", "?").reason, Reason.INVALID_PERIOD)
        self.assertEqual(
            api.set_dates(march.period.end, march.period.start).reason,
            Reason.INVALID_PERIOD,
        )
        self.assertEqual(api.snapshot(), march)
        self.work.selectPeriod("month", "3")
        year = api.snapshot().period
        self.assertEqual(year, AnalysisRange(date(2026, 1, 1), date(2026, 12, 31)))
        self.finish(api.set_period("hour", "14"))
        self.assertEqual(api.snapshot().period.hour, 14)
        self.finish(api.set_dates(year.start, year.end))
        self.assertEqual(api.snapshot().period, year)
        self.assertEqual(api.snapshot().scope_count, 2)

    def test_query_preserves_reader_filter_selection_and_sort(self):
        self.load()
        api, work = self.api, self.work
        self.finish(api.set_year(2026))
        self.finish(api.analyze())
        self.finish(api.set_sort(0, True))
        work.searchTerms("book")
        work.selectTerm("books")
        work.readTerm("books")
        before = work.termPage, work.termDetail, work.reader
        self.finish(api.set_year(2026))
        self.finish(api.analyze())
        self.assertEqual(api.snapshot().term_count, 2)
        self.assertEqual(api.terms("WALK"), (TermCount("walk", 2, 2),))
        self.assertEqual(api.terms(offset=1, limit=1), (TermCount("books", 2, 1),))
        self.finish(api.set_sort(0, True))
        self.assertEqual((work.termPage, work.termDetail, work.reader), before)
        self.assertTrue(work.details.ascending)
        work.sortTerms(0)
        self.assertFalse(work.details.ascending)
        api.set_period("month", "3")
        self.assertEqual(api.snapshot().stale_reason, StaleReason.PERIOD)
        self.assertEqual(api.terms(), ())
        self.assertEqual(api.generate_cloud().reason, Reason.STALE_ANALYSIS)

    def test_cache_and_explicit_reanalysis(self):
        self.load()
        api = self.api
        self.finish(api.analyze())
        revision = api.revision
        self.assertEqual(api.analyze().status, Status.SUCCEEDED)
        self.assertEqual(api.revision, revision)
        self.finish(api.set_year(2026))
        self.assertEqual(api.analyze().status, Status.SUCCEEDED)
        self.analyze.assert_called_once()
        self.work.analyze()
        self.finish(self.work.jobs.current)
        self.assertEqual(self.analyze.call_count, 2)
        self.assertGreater(api.revision.analysis, revision.analysis)

    def test_busy_cancel_and_failure_retain_result(self):
        self.load()
        api = self.api
        self.finish(api.analyze())
        previous = api.revision
        operation = api.analyze(force=True)
        task = api.snapshot().task
        self.assertEqual((task.id, task.status), (operation.task_id, Status.RUNNING))
        self.assertTrue(task.cancellable)
        self.assertEqual(api.analyze().reason, Reason.BUSY)
        self.assertFalse(self.work.state["canAnalyze"])
        self.assertEqual(api.cancel(task.id + 1).reason, Reason.NOT_CANCELLABLE)
        self.assertIs(api.cancel(task.id), operation)
        self.assertEqual(operation.status, Status.CANCELLING)
        self.finish(operation, Status.CANCELLED)
        self.assertEqual(api.revision, previous)
        self.assertIsNone(api.snapshot().task)
        self.analyze.side_effect = ValueError("分词失败")
        with self.assertLogs("wordkeep_qt.tasks", "ERROR"):
            failed = api.analyze(force=True)
            self.finish(failed, Status.FAILED)
        self.assertEqual(failed.error, "分词失败")
        self.assertEqual(api.snapshot().error, failed.error)
        self.assertEqual(api.revision, previous)

    def test_import_confirmation_tracks_workbench_decisions(self):
        api, work = self.api, self.work
        files = [self.root / "one.txt", self.root / "two.md"]
        for index, path in enumerate(files):
            path.write_text(f"walk books {index}", encoding="utf-8")
        batch = api.import_files(files)
        self.finish(batch, Status.WAITING)
        self.assertEqual(batch.reason, Reason.IMPORT_REVIEW)
        self.assertEqual(api.snapshot().task.id, batch.task_id)
        self.assertFalse(work.state["canImport"])
        work.articles.accept()
        self.finish(batch)
        self.assertEqual(api.snapshot().source, "articles")
        self.assertEqual(api.snapshot().scope_count, 2)
        self.finish(api.analyze())
        work.edits.stage("walk", "dictionary")
        before = api.snapshot()
        self.assertEqual(before.pending_edits, (("walk", "dictionary"),))
        for decision in ("cancel", "discard"):
            operation = api.import_files([self.source])
            self.finish(operation, Status.WAITING)
            self.assertEqual(operation.reason, Reason.CONFIRM_REPLACE)
            work.articles.resolve(True)
            self.assertEqual(operation.reason, Reason.CONFIRM_WORDS)
            self.assertEqual(api.analyze().reason, Reason.CONFIRM_WORDS)
            work.resolveWordEdits(decision)
            if decision == "cancel":
                self.finish(operation, Status.CANCELLED)
                self.assertEqual(api.snapshot(), before)
            else:
                self.finish(operation)
                self.assertEqual(api.snapshot().source, "records")
                self.assertGreater(api.revision.source, before.revision.source)
                self.assertEqual(api.snapshot().pending_edits, ())

    def test_import_review_cancel_and_modal_guards(self):
        self.load()
        api, work = self.api, self.work
        before = api.snapshot()
        path = self.root / "one.txt"
        path.write_text("walk books", encoding="utf-8")
        operation = api.import_files([path])
        self.finish(operation, Status.WAITING)
        self.assertEqual(api.import_files([path]).reason, Reason.IMPORT_REVIEW)
        work.articles.cancel()
        self.finish(operation, Status.CANCELLED)
        self.assertEqual(api.snapshot(), before)
        work.setDialogOpen(True)
        self.assertEqual(api.analyze().reason, Reason.DIALOG)
        work.setDialogOpen(False)
        work.openSettings(0)
        self.assertEqual(api.analyze().reason, Reason.SETTINGS)
        self.assertFalse(work.state["canAnalyze"])
        self.assertTrue(work.state["canReanalyze"])

    def test_import_failure_keeps_source_and_success_invalidates_old_revision(self):
        self.load()
        api = self.api
        self.finish(api.analyze())
        before = api.revision
        mixed = api.import_files([self.source, self.root / "a.txt"])
        self.assertEqual(mixed.status, Status.FAILED)
        self.assertEqual(mixed.error, self.work.error)
        empty = self.root / "empty.jsonl"
        empty.touch()
        with self.assertLogs("wordkeep_qt.tasks", "ERROR"):
            self.finish(api.import_files([empty]), Status.FAILED)
        self.assertEqual(api.revision, before)
        self.assertEqual(len(api.terms()), 2)
        self.load()
        self.assertGreater(api.revision.source, before.source)
        self.assertEqual(api.snapshot().period, before.period)
        self.assertEqual(api.terms(), ())
        path = self.root / "previous.png"
        self.assertEqual(
            api.export_png(path, expected=before).reason, Reason.REVISION_CHANGED
        )
        self.assertFalse(path.exists())

    def test_revision_tracks_cloud_and_preserves_existing_export(self):
        self.load()
        api = self.api
        self.finish(api.analyze())
        for key, value in (("font", FONT_PATH), ("width", 320), ("height", 180)):
            self.finish(api.set_layout(key, value))
        self.finish(api.generate_cloud())
        before = api.snapshot()
        self.assertTrue(before.exportable)
        self.assertEqual(api.generate_cloud().status, Status.SUCCEEDED)
        self.assertEqual(api.revision, before.revision)
        self.assertEqual((before.layout.width, before.layout.height), (320, 180))
        self.assertEqual(api.set_layout("scale", 0).reason, Reason.INVALID_ARGUMENT)
        self.finish(api.set_layout("width", 320))
        self.assertEqual(api.revision, before.revision)
        path = self.root / "cloud.png"
        self.finish(api.export_png(path.with_suffix(""), expected=before.revision))
        original = path.read_bytes()
        self.finish(api.set_layout("colormap", "viridis"))
        self.assertGreater(api.revision.layout, before.revision.layout)
        self.assertGreater(api.revision.image, before.revision.image)
        self.assertEqual(
            api.export_png(path, expected=before.revision).reason,
            Reason.REVISION_CHANGED,
        )
        self.assertEqual(path.read_bytes(), original)
        self.finish(api.export_png(path, expected=api.revision))
        self.assertEqual(path.read_bytes(), self.work.studio.output.png)
        self.assertNotEqual(path.read_bytes(), original)
        self.work.studio.setCloud("scale", 2)
        self.assertEqual(api.unavailable(Action.EXPORT), Reason.STALE_OUTPUT)
        self.assertFalse(self.work.state["canExport"])
        self.assertFalse(api.snapshot().exportable)

    def test_new_mask_invalidates_an_inflight_render(self):
        self.load()
        api = self.api
        self.finish(api.analyze())
        self.finish(api.set_layout("font", FONT_PATH))
        self.finish(api.set_layout("width", 320))
        self.finish(api.set_layout("height", 180))
        pending = api.generate_cloud()
        mask = self.root / "mask.png"

        image = QImage(320, 180, QImage.Format.Format_RGB32)
        image.fill(0)
        self.assertTrue(image.save(str(mask)))
        self.work.studio.chooseMask(QUrl.fromLocalFile(str(mask)))
        self.finish(pending, Status.BLOCKED)
        self.assertEqual(pending.reason, Reason.REVISION_CHANGED)
        self.assertFalse(api.snapshot().has_output)
        self.assertEqual(api.snapshot().layout.mask, mask.name)

    def test_shutdown_settles_a_queued_result_once(self):
        operation = self.api.import_files([self.source])
        statuses = []
        operation.changed.connect(lambda: statuses.append(operation.status))
        self.work.shutdown()
        self.app.processEvents()
        self.assertEqual(statuses, [Status.CANCELLED])
        self.assertEqual(self.api.snapshot().source, "empty")
        self.assertIsNone(self.api.snapshot().task)
        self.assertEqual(self.api.analyze().reason, Reason.CLOSING)
