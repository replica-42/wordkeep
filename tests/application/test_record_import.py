"""校验逐行记录的可选时间、路由与稳定排序。"""

import json

import pytest

from wordkeep.application.sources import read_records, validate_paths
from wordkeep.domain.sources import Document, DocumentOrigin
from wordkeep.domain.workspace import Workspace


def test_time_body_and_independent_internal_ids(tmp_path):
    row = {"create_at": "2026-03-04T21:30:00", "content": "朋友散步"}
    rows = [
        {**row, "id": "line:2"},
        row,
        row,
        {**row, "id": "line:2"},
        {**row, "id": None},
        {**row, "id": "  "},
        {**row, "id": {"other": 1}, "metadata": [1, 2]},
        {**row, "id": 2**64},
        {**row, "text": None, "created_at": "无效"},
        {"created_at": "2026-03-04", "text": "朋友散步"},
    ]
    path = tmp_path / "记录.NDJSON"
    path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8-sig")
    records = read_records(path)
    reopened = read_records(path)
    assert [r.origin for r in records] == [r.origin for r in reopened]
    assert {r.post.id for r in records}.isdisjoint(r.post.id for r in reopened)
    assert len({r.post.id for r in records}) == len(rows)
    assert all(r.post.text == "朋友散步" for r in records)
    assert records[1].origin.external_id is None
    assert records[7].origin.external_id == str(2**64)
    assert records[-1].require_time().clock is None
    assert all(isinstance(r, Document) for r in records)
    assert records[0].origin == DocumentOrigin(
        path.resolve(), line=1, external_id="line:2"
    )
    assert records[3].origin == DocumentOrigin(
        path.resolve(), line=4, external_id="line:2"
    )
    assert records[6].origin.external_id is None


@pytest.mark.parametrize(
    ("line", "field"),
    [
        ("", "空行"),
        ("[]", "对象"),
        ("broken", "JSON"),
        ('{"content":"朋友","created_at":null}', "created_at / create_at"),
        ('{"content":"朋友","create_at":""}', "created_at / create_at"),
        ('{"content":"朋友","create_at":20260301}', "created_at / create_at"),
        ('{"content":"朋友","created_at":"2026-03"}', "created_at / create_at"),
        ('{"content":"朋友","create_at":"2026-03-01T24:00"}', "created_at / create_at"),
        (
            '{"content":"朋友","create_at":"2026-03-01T12:00+00:60"}',
            "created_at / create_at",
        ),
        ('{"create_at":"2026-02-30","content":"朋友"}', "created_at / create_at"),
        ('{"created_at":"2026-03-04","text":123}', "text / content"),
        ('{"created_at":"2026-03-04","text":"  "}', "text / content"),
    ],
)
def test_error_points_at_line_and_field(tmp_path, line, field):
    path = tmp_path / "记录.jsonl"
    path.write_text(
        '{"created_at":"2026-03-01","text":"有效"}\n' + line + "\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="第 2 行.*" + field):
        read_records(path)


def test_optional_date_uses_only_record_fields(tmp_path):
    """同一文件允许部分记录没有日期，文件名、其他字段和正文均不补日期。"""
    path = tmp_path / "2026-01-01 日记.ndjson"
    path.write_text(
        '{"content":"2024-03-02 读书","date":"2024-03-02"}\n'
        '{"text":"上午","created_at":"2024-02-29","create_at":"2022-01-01"}\n'
        '{"content":"2024-03-02 读书"}\n',
        encoding="utf-8",
    )
    first, dated, last = read_records(path)
    assert first.timestamp is last.timestamp is None
    assert first.post.text == last.post.text and first.post.id != last.post.id
    assert dated.require_time().display == "2024-02-29"
    assert dated.require_time().clock is None
    work = Workspace()
    work.replace_documents((first, dated, last))
    assert work.documents == (dated, first, last)
    assert work.timeline.review.records == (dated,)


def test_local_clock_and_equal_times(tmp_path):
    times = [
        "2026-03-10T08:15",
        "2026-03-10 21:30",
        "2026-03-10 08:15:00.123Z",
        "2026-03-11T00:05:00+08:00",
        "2026-03-10T21:00:01-07:00",
        "2026-03-10",
        "2026-03-10 08:15:00",
        "2026-03-10T00:00:00",
    ]
    path = tmp_path / "记录.jsonl"
    path.write_text(
        "\n".join(
            json.dumps(dict(id=i, created_at=stamp, text="原文"))
            for i, stamp in enumerate(times)
        ),
        encoding="utf-8",
    )
    work = Workspace()
    rows = read_records(path)
    assert [r.require_time().display for r in rows] == times
    work.replace_documents(rows)
    records = work.documents
    assert [r.require_time().display for r in records] == [
        times[i] for i in (3, 1, 4, 2, 0, 6, 5, 7)
    ]
    assert str(records[0].require_time().day) == "2026-03-11"
    assert [
        r.origin.external_id
        for r in records
        if r.timestamp and r.timestamp.clock and r.timestamp.clock.hour == 0
    ] == [
        "3",
        "7",
    ]


def test_import_routing(tmp_path):
    path = tmp_path / "记录.ndjson"
    validate_paths([path, tmp_path, tmp_path / "文章.zip", tmp_path / "a.MD"])
    for invalid in ([], [path, tmp_path / "视频.mp4"]):
        with pytest.raises(ValueError):
            validate_paths(invalid)
