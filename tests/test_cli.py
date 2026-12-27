import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from rundelta.cli import main
from rundelta.store import History


class CliTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(temp.name)
        self.command = ("--", sys.executable, "-c", "print('first')")

    def invoke(self, *args, code=0):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            result = main(list(args))
        self.assertEqual(result, code, output.getvalue())
        return output.getvalue()

    def test_replay_and_checks(self):
        self.invoke("compare", code=2)
        self.invoke("record", "--quiet", "--name", "a", *self.command)
        self.invoke("compare", "--quiet", "--name", "a", "--fail-on-change")
        self.invoke("compare", "--quiet", "--name", "a", "--fail-on-change",
                    "--", sys.executable, "-c", "print('second')", code=1)
        with History() as db:
            self.assertEqual(db.baseline("a")["id"], 1)
            self.assertEqual(db.get(2)["argv"], list(self.command[1:]))
        self.assertIn("second", self.invoke("diff", "1", "3"))
        self.assertIn("first", self.invoke("history"))

    def test_read_commands_leave_history_directory_alone(self):
        self.invoke("history")
        self.invoke("diff", "1", "2", code=2)
        self.assertFalse(Path(".rundelta").exists())
        self.invoke("record", "--quiet", *self.command)
        ignore = Path(".rundelta/.gitignore")
        ignore.unlink()
        self.assertIn("first", self.invoke("history"))
        self.invoke("diff", "1", "1")
        self.assertFalse(ignore.exists())

    def test_history_limit(self):
        header = self.invoke("history", "--limit", "2").splitlines()
        self.assertEqual(len(header), 1)
        self.assertFalse(Path(".rundelta").exists())
        for name in ("one", "two", "three"):
            self.invoke("record", "--quiet", "--name", name, *self.command)
        rows = self.invoke("history").splitlines()
        self.assertEqual([row.split()[0] for row in rows[1:]], ["3", "2", "1"])
        self.assertIn("three", rows[1])
        self.assertIn("two", rows[2])
        self.assertEqual(self.invoke("history", "--limit", "2").splitlines(), rows[:3])
        self.assertEqual(self.invoke("history", "--limit", "5").splitlines(), rows)

    def test_invalid_history_limit(self):
        for limit in ("0", "-1", "1.5", "abc", str(2**63)):
            error = io.StringIO()
            with self.subTest(limit=limit), redirect_stderr(error):
                with self.assertRaises(SystemExit) as result:
                    main(["history", "--limit", limit])
                self.assertEqual(result.exception.code, 2)
                self.assertIn("--limit", error.getvalue())

    def test_failed_command(self):
        self.invoke("record", "--quiet", *self.command)
        self.invoke("record", "--quiet", "--", sys.executable, "-c", "exit(7)", code=7)
        with History() as db:
            self.assertEqual(db.baseline("default")["id"], 1)

    def test_watched_deletion_and_missing_metrics(self):
        Path("result.txt").write_text("baseline")
        self.invoke("record", "--watch", "result.txt", "--quiet", *self.command)
        Path("result.txt").unlink()
        output = self.invoke("compare", "--quiet", "--fail-on-change", code=1)
        self.assertIn("removed", output)
        self.invoke("record", "--metrics", "absent.json", "--quiet", *self.command, code=2)
        with History() as db:
            self.assertEqual(db.baseline("default")["id"], 1)
            self.assertTrue(db.get(3)["errors"])

    def test_report_escaping(self):
        self.invoke("record", "--quiet", *self.command)
        self.invoke("compare", "--quiet", "--html", "view.html",
                    "--", sys.executable, "-c", "print('<script>alert(1)</script>')")
        report = Path("view.html").read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;alert(1)", report)
        self.assertNotIn("<script>alert(1)", report)
        self.assertIn("Run #1", report)
        self.invoke("diff", "1", "2", "--html", "view.html")
        Path("other.html").write_text("unrelated")
        self.invoke("diff", "1", "2", "--html", "other.html", code=2)
        self.assertEqual(Path("other.html").read_text(), "unrelated")

    def test_metric_gate_and_timing(self):
        path = Path("metrics.json")
        path.write_text('{"loss": 1}')
        self.invoke("record", "--metrics", str(path), "--quiet", *self.command)
        path.write_text('{"loss": 0.2}')
        self.invoke("compare", "--quiet", "--fail-on-change", code=1)
        with History() as db:
            run = db.get(2)
            run["elapsed"] = db.get(1)["elapsed"] * 2
            db.save(run)
        self.invoke("diff", "1", "3", "--max-slowdown", "99", code=1)
        self.invoke("diff", "1", "3", "--max-slowdown", "100")
