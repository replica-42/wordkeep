"""校验带时间记录的解析、路由与稳定排序。"""

import json

import pytest

from wordkeep.application.sources import import_kind, read_records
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
        ('{"content":"朋友"}', "created_at / create_at"),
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
    assert import_kind([path]) == "records"
    assert (
        import_kind([tmp_path, tmp_path / "文章.zip", tmp_path / "a.MD"]) == "articles"
    )
    for invalid in ([], [path, path], [path, tmp_path], [tmp_path / "视频.mp4"]):
        with pytest.raises(ValueError):
            import_kind(invalid)
