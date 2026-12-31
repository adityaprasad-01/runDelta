import io
import json
import os
import re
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

    def invoke(self, *args, code=0, tty=False):
        output = io.StringIO()
        output.isatty = lambda: tty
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

    def test_color_auto_and_overrides(self):
        self.invoke("record", "--quiet", *self.command)
        self.invoke("compare", "--quiet", "--", sys.executable, "-c", "print('second')")
        diff = ("diff", "1", "2", "--fail-on-change")
        with patch.dict(os.environ, NO_COLOR=""):
            plain = self.invoke(*diff, code=1)
            self.assertNotIn("\x1b", plain)
            self.assertEqual(self.invoke(*diff, "--color", "auto", code=1), plain)
            colored = self.invoke(*diff, tty=True, code=1)
            self.assertIn("\x1b[31m-first\x1b[0m", colored)
            self.assertIn("\x1b[32m+second\x1b[0m", colored)
            self.assertEqual(re.sub(r"\x1b\[\d+m", "", colored), plain)
            self.assertEqual(self.invoke(*diff, "--color", "never", tty=True, code=1), plain)
        with patch.dict(os.environ, NO_COLOR="0"):
            self.assertEqual(self.invoke(*diff, tty=True, code=1), plain)
            self.assertEqual(self.invoke(*diff, "--color", "always", code=1), colored)

    def test_compare_color_stays_out_of_history_and_reports(self):
        Path("results").mkdir()
        Path("results/before.txt").write_text("first")
        self.invoke("record", "--quiet", "--watch", "results", *self.command)
        Path("results/before.txt").rename("results/after.txt")
        output = self.invoke("compare", "--quiet", "--color", "always", "--html", "view.html",
                             "--markdown", "summary.md", "--", sys.executable, "-c", "print('second')")
        self.assertIn("\x1b[33mchanged", output)
        self.assertIn("\x1b[31mremoved", output)
        self.assertIn("\x1b[32madded", output)
        self.assertIn("\x1b[32m+second\x1b[0m", output)
        self.assertNotIn("\x1b", Path("view.html").read_text(encoding="utf-8"))
        self.assertNotIn("\x1b", Path("summary.md").read_text(encoding="utf-8"))
        with History() as db:
            self.assertEqual(db.get(2)["streams"]["stdout"]["text"].splitlines(), ["second"])
        self.assertNotIn("\x1b", self.invoke("diff", "1", "2", "--color", "never"))

    def test_empty_history_keeps_hint_off_stdout(self):
        for args in (["history"], ["history", "--limit", "2"], ["history", "--limit", "5"]):
            with self.subTest(args=args):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    self.assertEqual(main(args), 0)
                self.assertEqual(out.getvalue(), " ID   Started (UTC)         Exit    Time   Baseline   Command\n")
                self.assertEqual(err.getvalue(), "No runs here yet. Try rundelta record -- python --version\n")
                self.assertFalse(Path(".rundelta").exists())

    def test_saved_history_needs_no_hint(self):
        self.invoke("record", "--quiet", *self.command)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(main(["history"]), 0)
        self.assertIn("first", out.getvalue())
        self.assertEqual(err.getvalue(), "")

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

    def test_invalid_diff_ids(self):
        for position in (0, 1):
            for invalid in ("0", "-1", str(2**63), "1.5", "abc"):
                ids = ["1", "1"]
                ids[position] = invalid
                error = io.StringIO()
                with self.subTest(position=position, invalid=invalid), redirect_stderr(error):
                    with patch("rundelta.cli.History", wraps=History) as history:
                        with self.assertRaises(SystemExit) as result:
                            main(["diff", *ids])
                        self.assertEqual(result.exception.code, 2)
                        history.assert_not_called()
                    self.assertIn(("before", "after")[position], error.getvalue())
                    self.assertEqual(list(Path.cwd().iterdir()), [])

    def test_diff_id_boundary_and_missing_run(self):
        maximum = str(2**63 - 1)
        self.assertIn(f"No run #{maximum} in this directory.",
                      self.invoke("diff", maximum, "1", code=2))
        self.assertEqual(list(Path.cwd().iterdir()), [])
        self.invoke("record", "--quiet", *self.command)
        self.assertIn(f"No run #{maximum} in this directory.",
                      self.invoke("diff", "1", maximum, code=2))
        self.assertIn("No run #2 in this directory.",
                      self.invoke("diff", "1", "2", code=2))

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

    def test_inline_diff_truncation_notice_in_terminal_and_html(self):
        result = Path("result.txt")
        result.write_text("before\n", encoding="utf-8")
        self.invoke("record", "--quiet", "--watch", str(result), *self.command)
        result.write_text("after\n" * 20 + "x" * 17_000, encoding="utf-8")
        output = self.invoke("compare", "--quiet", "--html", "view.html")
        report = Path("view.html").read_text(encoding="utf-8")
        notice = "inline diff truncated at 16,384 characters"
        summary = next(line for line in output.splitlines() if "./result.txt" in line)
        self.assertIn("changed", summary)
        self.assertIn(notice, summary)
        self.assertIn(notice, report)
        self.assertNotIn("first 32 KiB shown", report)
        self.assertIn(notice, self.invoke("diff", "1", "2", "--fail-on-change", code=1))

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

    def test_json_comparison_and_privacy(self):
        result = Path("private-file.txt")
        result.write_text("private file contents", encoding="utf-8")
        self.invoke("record", "--quiet", "--watch", str(result), *self.command)
        result.unlink()
        path = Path("results.json")
        output = self.invoke("compare", "--quiet", "--json", str(path), "--fail-on-change",
                             "--markdown", "summary.md", "--html", "report.html",
                             "--", sys.executable, "-c", "print('private stdout sentinel')", code=1)
        self.assertIn("Measurement", output)
        self.assertIn("Check failed", output)
        self.assertTrue(Path("summary.md").is_file())
        self.assertTrue(Path("report.html").is_file())
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        self.assertEqual(data["format"], "rundelta-summary")
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["before"], {"run_id": 1, "exit_code": 0})
        self.assertEqual(data["after"], {"run_id": 2, "exit_code": 0})
        self.assertEqual(data["changes"], {"streams": 1, "files": 1,
                                           "custom_metrics": 0, "exit_codes": 0})
        for private in ("private stdout sentinel", "private file contents", str(result),
                        "print('first')", sys.executable):
            self.assertNotIn(private, raw)
        self.invoke("diff", "1", "2", "--json", str(path))
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), data)
        self.invoke("compare", "--quiet", "--json", str(path), "--fail-on-change",
                    "--", sys.executable, "-c", "exit(7)", code=7)
        failed = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(failed["after"], {"run_id": 3, "exit_code": 7})
        self.assertEqual(failed["changes"]["exit_codes"], 1)

    def test_json_numeric_measurements_and_custom_metrics(self):
        self.invoke("record", "--quiet", *self.command)
        with History() as db:
            base = db.get(1)
            before = dict(base, elapsed=2, cpu=None, peak=0,
                          metrics={"probes": 10, "removed": 1, "Wall time": 50})
            after = dict(base, elapsed=3, cpu=0.3, peak=12 * 1048576,
                         metrics={"probes": 4, "added": 7, "Wall time": 50})
            ids = [str(db.save(run)) for run in (before, after)]
        path = Path("results.json")
        self.invoke("diff", *ids, "--json", str(path), "--max-slowdown", "10", code=1)
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["measurements"], {
            "wall_time": {"unit": "s", "before": 2, "after": 3,
                          "delta": 1, "delta_percent": 50},
            "cpu_time": {"unit": "s", "before": None, "after": 0.3,
                         "delta": None, "delta_percent": None},
            "peak_rss": {"unit": "MiB", "before": 0, "after": 12,
                         "delta": 12, "delta_percent": None},
        })
        self.assertEqual(data["custom_metrics"], {
            "probes": {"before": 10, "after": 4, "delta": -6},
            "removed": {"before": 1, "after": None, "delta": None},
            "added": {"before": None, "after": 7, "delta": None},
            "Wall time": {"before": 50, "after": 50, "delta": 0},
        })
        self.assertEqual(data["changes"]["custom_metrics"], 3)

    def test_json_capture_warnings_without_private_paths(self):
        self.invoke("record", "--quiet", *self.command)
        self.invoke("record", "--quiet", "--metrics", "secret-path.json", *self.command, code=2)
        path = Path("results.json")
        self.invoke("diff", "1", "2", "--json", str(path), code=2)
        raw = path.read_text(encoding="utf-8")
        self.assertEqual(json.loads(raw)["warnings"], {"capture_incomplete": True,
                                                       "capture_settings_differ": True})
        self.assertNotIn("secret-path.json", raw)
        self.invoke("diff", "1", "1", "--json", str(path))
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["warnings"],
                         {"capture_incomplete": False, "capture_settings_differ": False})

    def test_json_preserves_unrelated_files_and_rejects_bad_extension(self):
        self.invoke("record", "--quiet", *self.command)
        path = Path("results.json")
        for content in ('{"accuracy": 0.9}', "invalid JSON", "[]",
                        '{"format": "rundelta-summary", "schema_version": 2}',
                        '{"format": "rundelta-summary", "schema_version": true}'):
            with self.subTest(content=content):
                path.write_text(content, encoding="utf-8")
                output = self.invoke("compare", "--quiet", "--json", str(path),
                                     "--", sys.executable, "-c",
                                     "from pathlib import Path; Path('ran').touch()", code=2)
                self.assertIn("Refusing to overwrite", output)
                self.assertEqual(path.read_text(encoding="utf-8"), content)
                self.assertFalse(Path("ran").exists())
        self.invoke("diff", "1", "1", "--json", "results.txt", code=2)
        self.assertFalse(Path("results.txt").exists())

    def test_json_refuses_symbolic_link(self):
        self.invoke("record", "--quiet", *self.command)
        self.invoke("diff", "1", "1", "--json", "generated.json")
        target = Path("generated.json")
        original = target.read_bytes()
        try:
            Path("link.json").symlink_to(target)
        except OSError:
            self.skipTest("symlink unavailable")
        output = self.invoke("diff", "1", "1", "--json", "link.json", code=2)
        self.assertIn("symbolic link", output)
        self.assertEqual(target.read_bytes(), original)

    def test_json_rechecks_path_after_command(self):
        self.invoke("record", "--quiet", *self.command)
        output = self.invoke("compare", "--quiet", "--json", "results.json",
                             "--", sys.executable, "-c",
                             "from pathlib import Path; Path('results.json').write_text('unrelated')",
                             code=2)
        self.assertIn("Refusing to overwrite", output)
        self.assertEqual(Path("results.json").read_text(encoding="utf-8"), "unrelated")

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

    def test_missing_baseline_recovery_workflow(self):
        # Attempt to compare against a missing named baseline.
        output = self.invoke(
            "compare", "--name", "my demo", *self.command, code=2
        )

        # The child command was not executed: no runs were saved.
        with History() as db:
            self.assertEqual(len(list(db.list_runs())), 0)

        # The error message includes a directly-runnable recovery command
        # that preserves the baseline name and double-quotes names with spaces.
        self.assertIn(
            'rundelta record --name "my demo" -- python --version', output
        )

        # Follow the suggested recovery command to record the baseline.
        self.invoke(
            "record", "--name", "my demo", "--quiet",
            "--", sys.executable, "--version"
        )

        # Compare against the newly recorded baseline succeeds.
        self.invoke(
            "compare", "--name", "my demo", "--quiet", *self.command
        )
