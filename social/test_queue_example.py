"""Offline tests for queue_example.py. Run from the repo root:
    python -m unittest discover -s social -p "test_*.py"
"""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import queue_example as Q

HERE = Path(__file__).parent
NOW = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)


def run_main(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = Q.main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


class Queue(unittest.TestCase):
    def setUp(self):
        self.sched = Q.DemoScheduler()
        self.posts = Q.load_posts(HERE / "sample_posts.json", NOW)
        self.ctx = Q.build_ctx(self.sched, NOW, HERE)

    def test_sample_posts_load_with_relative_times(self):
        self.assertEqual(len(self.posts), 4)
        self.assertEqual(self.posts[0]["when"] - NOW, timedelta(hours=72))
        self.assertNotIn("_comment", self.posts[0])

    def test_dry_run_sends_nothing(self):
        with redirect_stdout(io.StringIO()) as out:
            queued, refused = Q.run_queue(self.posts, self.sched, self.ctx, apply=False)
        self.assertEqual((len(queued), len(refused)), (3, 1))
        self.assertEqual(self.sched.created, [])
        self.assertIn("WOULD QUEUE", out.getvalue())

    def test_apply_schedules_only_passing_posts(self):
        with redirect_stdout(io.StringIO()):
            queued, _ = Q.run_queue(self.posts, self.sched, self.ctx, apply=True)
        self.assertEqual(self.sched.created, queued)
        self.assertTrue(all("$" not in (p.get("content") or "") for p in self.sched.created))

    def test_refused_post_reports_the_reason(self):
        with redirect_stdout(io.StringIO()) as out:
            Q.run_queue(self.posts, self.sched, self.ctx, apply=False)
        self.assertIn("no-price", out.getvalue())

    def test_local_image_info_reads_real_files_first(self):
        png = (b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR" + (640).to_bytes(4, "big")
               + (480).to_bytes(4, "big") + b"\x08\x02\x00\x00\x00")
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "pic.png").write_bytes(png)
            info = Q.local_image_info({"image": "pic.png", "image_meta": {"w": 1, "h": 1, "bytes": 1}}, Path(d))
        self.assertEqual((info["w"], info["h"]), (640, 480))

    def test_missing_image_without_meta_is_an_error(self):
        self.assertIn("missing", Q.local_image_info({"image": "nope.png"}, HERE)["err"])


class Cli(unittest.TestCase):
    def test_default_run_is_a_dry_run(self):
        code, out, _ = run_main()
        self.assertEqual(code, 1)                      # one refused post in the sample
        self.assertIn("DRY RUN", out)
        self.assertNotIn("scheduled as", out)

    def test_apply_without_base_url_is_refused(self):
        code, _, err = run_main("--apply")
        self.assertEqual(code, 2)
        self.assertIn("--base-url", err)

    def test_base_url_without_key_is_refused(self):
        os.environ.pop("SCHEDULER_API_KEY_TEST", None)
        code, _, err = run_main("--base-url", "https://scheduler.example.com/api", "--key-env", "SCHEDULER_API_KEY_TEST")
        self.assertEqual(code, 2)
        self.assertIn("SCHEDULER_API_KEY_TEST", err)

    def test_bad_posts_file(self):
        self.assertEqual(run_main("--posts", HERE / "missing.json")[0], 2)


if __name__ == "__main__":
    unittest.main()
