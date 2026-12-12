"""Imported post order also determines reading order and analysis examples."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from wordkeep_qt.annual import Summary
from wordkeep_qt.posts import read_posts


class PostTimeTest(TestCase):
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
