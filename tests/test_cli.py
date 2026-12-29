import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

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

    def test_version(self):
        output = io.StringIO()
        with patch("rundelta.cli.version", return_value="9.8.7") as lookup:
            with redirect_stdout(output), self.assertRaises(SystemExit) as result:
                main(["--version"])
        lookup.assert_called_once_with("rundelta-cli")
        self.assertEqual(result.exception.code, 0)
        self.assertEqual(output.getvalue(), "rundelta 9.8.7\n")
        self.assertEqual(list(Path.cwd().iterdir()), [])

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

    def test_html_measurement_legend_follows_comparison_order(self):
        self.invoke("record", "--quiet", *self.command)
        self.invoke("compare", "--quiet", *self.command)
        for before, after in ((1, 2), (2, 1)):
            with self.subTest(before=before, after=after):
                path = Path(f"report-{before}-{after}.html")
                self.invoke("diff", str(before), str(after), "--html", str(path))
                report = path.read_text(encoding="utf-8")
                self.assertIn("Top bar: Before (gray). Bottom bar: After (purple).", report)
                self.assertIn(f"Before &nbsp; #{before}", report)
                self.assertIn(f"After &nbsp; #{after}", report)

    def test_markdown_comparison_and_privacy(self):
        result_path = Path("private-filename.txt")
        result_path.write_text("private file contents")
        self.invoke("record", "--quiet", "--watch", str(result_path), *self.command)
        result_path.unlink()
        path = Path("summary.md")
        self.invoke("compare", "--quiet", "--markdown", str(path), "--fail-on-change",
                    "--", sys.executable, "-c", "print('private command argument')", code=1)
        summary = path.read_text(encoding="utf-8")
        self.assertIn("Run #1", summary)
        self.assertIn("Run #2", summary)
        self.assertIn("| Measurement | Before | After | Change |", summary)
        self.assertIn("Output changes: 1; file changes: 1; exit changes: 0.", summary)
        for private in ("private command argument", "private file contents", str(result_path),
                        sys.executable):
            self.assertNotIn(private, summary)
        self.invoke("compare", "--quiet", "--markdown", str(path),
                    "--", sys.executable, "-c", "exit(7)", code=7)
        self.assertIn("exit changes: 1", path.read_text(encoding="utf-8"))

    def test_markdown_capture_warnings(self):
        private = "private-missing.json"
        self.invoke("record", "--quiet", *self.command)
        self.invoke("record", "--quiet", "--metrics", private, *self.command, code=2)
        self.invoke("record", "--quiet", "--watch", "private.txt", *self.command)
        path = Path("summary.md")
        for before, after, incomplete, mismatch in (
            ("1", "1", False, False),
            ("2", "2", True, False),
            ("1", "3", False, True),
            ("1", "2", True, True),
            ("2", "1", True, True),
        ):
            with self.subTest(before=before, after=after):
                self.invoke("diff", before, after, "--markdown", str(path),
                            code=2 if incomplete else 0)
                summary = path.read_text(encoding="utf-8")
                header, table = summary.split("| Measurement |", 1)
                self.assertEqual("Capture incomplete" in header, incomplete)
                self.assertEqual("different capture settings" in header, mismatch)
                self.assertNotIn("Warning", table)
                for secret in (private, "private.txt", "print('first')", sys.executable):
                    self.assertNotIn(secret, summary)

    def test_markdown_measurements_and_names(self):
        self.invoke("record", "--quiet", *self.command)
        with History() as db:
            baseline = db.get(1)
            name = "débit|<em>\r\n*rate* [x](url) `tick`"
            before = dict(baseline, elapsed=1, cpu=None, peak=1048576,
                          metrics={name: 2, "removed": 1})
            after = dict(baseline, elapsed=1.25, cpu=0, peak=2097152,
                         metrics={name: 5, "added": 7})
            ids = [str(db.save(run)) for run in (before, after)]
        path = Path("summary.md")
        self.invoke("diff", *ids, "--markdown", str(path), "--max-slowdown", "10", code=1)
        summary = path.read_text(encoding="utf-8")
        self.assertIn("| Wall time | 1.000 s | 1.250 s | +25.0% |", summary)
        self.assertIn("| CPU time | n/a | 0.000 s | n/a |", summary)
        self.assertIn("| Peak RSS | 1.000 MiB | 2.000 MiB | +100.0% |", summary)
        self.assertIn("| removed | 1 | n/a | n/a |", summary)
        self.assertIn("| added | n/a | 7 | n/a |", summary)
        row, = [line for line in summary.splitlines() if "débit" in line]
        self.assertEqual(row.count("|"), 5)
        self.assertTrue(row.endswith("| 2 | 5 | +3 |"))
        self.assertNotIn("<em>", row)
        self.assertNotIn("*rate*", row)
        self.assertNotIn("[x](url)", row)
        self.assertNotIn("`tick`", row)

    def test_markdown_preserves_unrelated_file_before_running(self):
        self.invoke("record", "--quiet", *self.command)
        existing = Path("notes.md")
        existing.write_text("# My notes")
        output = self.invoke("compare", "--quiet", "--markdown", str(existing),
                             "--", sys.executable, "-c",
                             "from pathlib import Path; Path('ran').touch()", code=2)
        self.assertIn("Refusing to overwrite", output)
        self.assertEqual(existing.read_text(), "# My notes")
        self.assertFalse(Path("ran").exists())
        self.invoke("diff", "1", "1", "--markdown", "summary.txt", code=2)
        self.assertFalse(Path("summary.txt").exists())

    def test_markdown_refuses_symbolic_link(self):
        self.invoke("record", "--quiet", *self.command)
        self.invoke("diff", "1", "1", "--markdown", "generated.md")
        target = Path("generated.md")
        original = target.read_bytes()
        try:
            Path("link.md").symlink_to(target)
        except OSError:
            self.skipTest("symlink unavailable")
        output = self.invoke("diff", "1", "1", "--markdown", "link.md", code=2)
        self.assertIn("symbolic link", output)
        self.assertEqual(target.read_bytes(), original)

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


class CsvDiffTest(unittest.TestCase):
    def test_csv_handling_edge_cases(self):
        old_csv = 'col1,col2\n"line1\nline2",val2\n'
        new_csv = 'col1,col2\n"line1\nline2",val3\n'
        before = dict(errors=[], status=0, streams={}, files={"./data.csv": {"size": len(old_csv), "digest": "a", "text": old_csv, "truncated": False}})
        after = dict(errors=[], status=0, streams={}, files={"./data.csv": {"size": len(new_csv), "digest": "b", "text": new_csv, "truncated": False}})
        diffs = changes(before, after)
        self.assertEqual(len(diffs), 1)
        self.assertIn('+"[\"line1\\nline2\", \"val3\"]"', diffs[0].detail)

        old_csv_comma = 'a,b\n"hello, \"world\"",1\n'
        new_csv_comma = 'a,b\n"hello, \"world\"",2\n'
        before_comma = dict(errors=[], status=0, streams={}, files={"./data.csv": {"size": len(old_csv_comma), "digest": "a", "text": old_csv_comma, "truncated": False}})
        after_comma = dict(errors=[], status=0, streams={}, files={"./data.csv": {"size": len(new_csv_comma), "digest": "b", "text": new_csv_comma, "truncated": False}})
        diffs_comma = changes(before_comma, after_comma)
        self.assertEqual(len(diffs_comma), 1)
        self.assertIn('+"[\"hello, \\\"world\\\"", \"2\"]"', diffs_comma[0].detail)

        malformed_csv = 'a,b\n"unclosed quote\n'
        before_malformed = dict(errors=[], status=0, streams={}, files={"./data.csv": {"size": len(malformed_csv), "digest": "a", "text": malformed_csv, "truncated": False}})
        after_malformed = dict(errors=[], status=0, streams={}, files={"./data.csv": {"size": len(malformed_csv), "digest": "a", "text": malformed_csv, "truncated": False}})
        diffs_malformed = changes(before_malformed, after_malformed)
        self.assertEqual(len(diffs_malformed), 0)
