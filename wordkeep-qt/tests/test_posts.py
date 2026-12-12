"""Imported post order also determines reading order and analysis examples."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from wordkeep_qt.annual import Summary
from wordkeep_qt.posts import read_posts


class PostTimeTest(TestCase):
    def test_only_time_and_body_are_required_and_each_line_is_independent(self) -> None:
        wwg = {"create_at": "2026-03-04T21:30:00", "content": "朋友散步"}
        rows = [
            {**wwg, "id": "line:2"},
            wwg,
            wwg,
            {**wwg, "id": "line:2"},
            {**wwg, "id": None},
            {**wwg, "id": "  "},
            {**wwg, "id": {"other": 1}, "metadata": [1, 2]},
            {**wwg, "id": 2**64},
            {**wwg, "text": None, "created_at": "无效"},
            {"created_at": "2026-03-04", "text": "朋友散步"},
        ]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "posts.jsonl"
            path.write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
            )
            posts = read_posts(path)
            self.assertEqual(posts, read_posts(path))
        self.assertEqual(len(posts), len(rows))
        self.assertEqual(len({post.post.id for post in posts}), len(rows))
        self.assertTrue(all(post.post.text == "朋友散步" for post in posts))
        self.assertEqual(len(Summary(posts).hours[21]), len(rows) - 1)

    def test_bad_time_or_body_reports_the_line_and_field(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "posts.ndjson"
            valid = {"create_at": "2026-03-04", "content": "朋友散步"}
            for row, field in (
                ({"content": "朋友"}, "created_at / create_at"),
                ({**valid, "create_at": "2026-02-30"}, "created_at / create_at"),
                ({"created_at": "2026-03-04"}, "text / content"),
                ({**valid, "content": 123}, "text / content"),
                ({**valid, "content": "   "}, "text / content"),
            ):
                with self.subTest(row=row):
                    path.write_text(
                        json.dumps(valid) + "\n" + json.dumps(row), encoding="utf-8"
                    )
                    with self.assertRaisesRegex(ValueError, f"第 2 行.*{field}"):
                        read_posts(path)

    def test_sort_by_local_clock_and_preserve_original_timestamps(self) -> None:
        timestamps = [
            "2026-03-10T08:15",
            "2026-03-10 21:30",
            "2026-03-10 08:15:00.123Z",
            "2026-03-11T00:05:00+08:00",
            "2026-03-10T21:00:01-07:00",
            "2026-03-10",
            "2026-03-10 08:15:00",
            "2026-03-10T00:00:00",
        ]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "posts.jsonl"
            path.write_text(
                "".join(
                    json.dumps(dict(id=i, created_at=stamp, text="博文")) + "\n"
                    for i, stamp in enumerate(timestamps)
                ),
                encoding="utf-8",
            )
            posts = read_posts(path)
        self.assertEqual(
            [post.created_at for post in posts],
            [timestamps[i] for i in (3, 1, 4, 2, 0, 6, 5, 7)],
        )
        summary = Summary(posts)
        self.assertEqual(str(posts[0].day), "2026-03-11")
        self.assertEqual([p.post.id for p in summary.hours[0]], ["3", "7"])
        self.assertEqual([p.post.id for p in summary.hours[21]], ["1", "4"])
