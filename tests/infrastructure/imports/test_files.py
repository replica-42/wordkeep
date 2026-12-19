"""检查文件读取保留源数据，便于上层分配标识和核对容量。"""

from contextlib import closing
from pathlib import Path
from threading import Event
from zipfile import ZipFile

from wordkeep.infrastructure.imports import DocumentReader, iter_records, scan_files


def test_ai_guide_record_examples(tmp_path):
    """仓库里的独立整理指令仍使用拾言可读的日期、时区和换行格式。"""
    guide = Path(__file__).resolve().parents[3] / "docs/usage/LLM_USAGE.md"
    example = guide.read_text(encoding="utf-8").split("```text\n")[1].split("\n```")[0]
    path = tmp_path / "posts.jsonl"
    lines = [line for line in example.splitlines() if line.startswith("{")]
    path.write_text("\n".join(lines), encoding="utf-8")
    dated, undated, timed = iter_records(path)
    assert dated.timestamp.local_time is None
    assert undated.timestamp is None
    assert timed.timestamp.raw == "2026-04-06T18:30:00+08:00"
    assert "\n" in timed.text


def test_record_fields_keep_file_order_and_raw_ids(tmp_path):
    path = tmp_path / "日记.jsonl"
    path.write_text(
        '{"id":7,"created_at":"2025-03-01","text":"春天"}\n'
        '{"id":7,"create_at":"2026-03-01","content":"又一年"}\n'
        '{"id":{"other":1},"created_at":"2026-05-01","text":"出游"}\n',
        encoding="utf-8-sig",
    )
    rows = list(iter_records(path))
    assert [(r.line, r.identifier, r.text) for r in rows] == [
        (1, 7, "春天"),
        (2, 7, "又一年"),
        (3, {"other": 1}, "出游"),
    ]


def test_same_named_zip_members_keep_source_and_byte_count(tmp_path):
    path = tmp_path / "文集.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("02/札记.txt", "冬日")
        archive.writestr("01/札记.txt", "秋日\r\n")
    files, skipped = scan_files([path], Event())
    assert not skipped
    assert [f.source for f in files] == [(path, "01/札记.txt"), (path, "02/札记.txt")]
    with closing(DocumentReader()) as reader:
        assert [reader.read(f) for f in files] == ["秋日\n", "冬日"]
        assert reader.bytes_read == len("秋日\r\n冬日".encode())
