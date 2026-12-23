"""从同一个工作台操作记录、文章、词表和成图，手动控制任务交付顺序。"""

from collections import deque
from concurrent.futures import Executor, Future
from unittest.mock import Mock

import pytest

from wordkeep.application import (
    Preferences,
    Status,
    WorkbenchAPI,
)
from wordkeep.engines.analysis import AnalysisRunner, AnnotatedSentence, Token


class Controlled(Executor):
    """按测试指定的顺序运行计算与投递回调。"""

    def __init__(self):
        """计算和提交各有一条队列。"""
        self.work = deque()
        self.callbacks = deque()

    def submit(self, fn, /, *args, **kwargs):
        """先保存任务，待 run 触发计算。"""
        future = Future()

        def execute():
            if future.set_running_or_notify_cancel():
                try:
                    future.set_result(fn(*args, **kwargs))
                except Exception as error:
                    future.set_exception(error)

        self.work.append(execute)
        return future

    def run(self):
        """完成一次后台计算，回调仍在队列中。"""
        self.work.popleft()()

    def deliver(self):
        """执行积累的进度和完成回调。"""
        while self.callbacks:
            self.callbacks.popleft()()

    def finish(self, op, status=Status.SUCCEEDED):
        """运行尚未结束的任务，并返回同一操作对象。"""
        if op.status in (Status.RUNNING, Status.CANCELLING):
            self.run()
            self.deliver()
        assert op.status == status, (op.reason, op.error)
        assert op.done == (status != Status.WAITING)
        return op


@pytest.fixture
def control():
    return Controlled()


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "记录.jsonl"
    path.write_text(
        '{"create_at":"2026-03-04 14:00","content":"walk books books"}\n'
        '{"create_at":"2026-05-01 12:00","content":"walk"}\n',
        encoding="utf-8",
    )
    return path


@pytest.fixture
def runner():
    class Nouns:
        """将空格分隔的词标为名词，让工作台使用真实统计和汇总。"""

        def annotate(self, sentences, dictionary):
            """保留句子顺序，便于测试跨篇次数和原文关联。"""
            for text in sentences:
                yield AnnotatedSentence(
                    text, tuple(Token(w, "NN") for w in text.split())
                )

    return Mock(wraps=AnalysisRunner(Nouns, workers=1), spec=AnalysisRunner)


@pytest.fixture
def api(tmp_path, runner, control):
    api = WorkbenchAPI(
        Preferences(tmp_path / "profile"),
        runner=runner,
        executor=control,
        dispatch=control.callbacks.append,
    )
    yield api
    api.shutdown()


@pytest.fixture
def loaded(api, control, source):
    control.finish(api.import_files([source]))
    return api


@pytest.fixture
def analyzed(loaded, control, font_path):
    control.finish(loaded.analyze())
    for key, value in (("font", str(font_path)), ("width", 320), ("height", 180)):
        control.finish(loaded.set_layout(key, value))
    return loaded
