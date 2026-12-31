import io
import os
import sqlite3
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from rundelta.benchmark import spread, statistics
from rundelta.cli import main
from rundelta.store import History


class BenchmarkTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(temp.name)
        self.command = [sys.executable, "-c", "print('benchmark')"]

    def invoke(self, *args, code=0):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            result = main(list(args))
        self.assertEqual(result, code, output.getvalue())
        return output.getvalue()

    @staticmethod
    def sample(elapsed, status=0, errors=None):
        return dict(elapsed=elapsed, status=status, errors=errors or [])

    def test_successful_series_discards_warmup_and_leaves_baseline(self):
        self.invoke("record", "--quiet", "--name", "original", "--", *self.command)
        times = iter([9, 0.120, 0.110, 0.480, 0.130, 0.100])

        def execute(argv, live):
            self.assertEqual(argv, self.command)
            self.assertFalse(live)
            self.assertIn("6 times (1 warmup + 5 measured)", sys.stdout.getvalue())
            self.assertIn("may overwrite files", sys.stdout.getvalue())
            with Path("calls.txt").open("a", encoding="utf-8") as file:
                file.write("call\n")
            return self.sample(next(times))

        with patch("rundelta.cli.execute", side_effect=execute) as runner:
            output = self.invoke("benchmark", "--warmup", "1", "--runs", "5", "--", *self.command)
        self.assertEqual(runner.call_count, 6)
        self.assertEqual(Path("calls.txt").read_text().splitlines(), ["call"] * 6)
        self.assertIn("Saved B1  median 0.120 s  min 0.100 s  max 0.480 s", output)
        with History(read_only=True) as db:
            series = db.get_benchmark(1)
            self.assertEqual(series["samples"], [0.120, 0.110, 0.480, 0.130, 0.100])
            self.assertIsNone(series["failure"])
            self.assertEqual(series["argv"], self.command)
            self.assertEqual(series["status"], 0)
            self.assertEqual(db.baseline("original")["id"], 1)
            self.assertEqual(len(list(db.list_runs())), 1)
        self.invoke("compare", "--quiet", "--name", "original")
        with History(read_only=True) as db:
            self.assertEqual(db.get(2)["id"], 2)
            self.assertEqual(db.baseline("original")["id"], 1)

    def test_median_even_and_single_sample_and_history_order(self):
        with patch("rundelta.cli.execute", side_effect=[self.sample(4), self.sample(2), self.sample(7)]):
            first = self.invoke("benchmark", "--runs", "2", "--", *self.command)
            second = self.invoke("benchmark", "--runs", "1", "--", *self.command)
        self.assertIn("median 3.000 s  min 2.000 s  max 4.000 s", first)
        self.assertIn("median 7.000 s  spread n/a", second)
        with patch("rundelta.cli.execute") as runner:
            rows = self.invoke("history", "--benchmarks").splitlines()
            limited = self.invoke("history", "--benchmarks", "--limit", "1").splitlines()
            runner.assert_not_called()
        self.assertEqual([row.split()[0] for row in rows[1:]], ["B2", "B1"])
        self.assertEqual(limited, rows[:2])

    def test_stops_at_failed_measured_run(self):
        samples = iter([self.sample(9), self.sample(0.12), self.sample(0.11),
                        self.sample(0.48, status=7)])

        def execute(argv, live):
            with Path("calls.txt").open("a", encoding="utf-8") as file:
                file.write("call\n")
            return next(samples)

        Path("calls.txt").write_text("call\n" * 6, encoding="utf-8")
        with patch("rundelta.cli.execute", side_effect=execute) as runner:
            output = self.invoke("benchmark", "--warmup", "1", "--runs", "5",
                                 "--", *self.command, code=7)
        self.assertEqual(runner.call_count, 4)
        self.assertEqual(Path("calls.txt").read_text().splitlines(), ["call"] * 10)
        self.assertIn("Measured run 3 of 5 failed (exit 7)", output)
        self.assertIn("4 execution attempts", output)
        self.assertIn("incomplete (2 successful measurements)", output)
        self.assertNotIn("median", output)
        with History(read_only=True) as db:
            series = db.get_benchmark(1)
            self.assertEqual(series["samples"], [0.12, 0.11])
            self.assertEqual(series["failure"]["phase"], "measured")
            self.assertEqual(series["failure"]["index"], 3)
            self.assertEqual(series["status"], 7)
        self.assertIn("incomplete", self.invoke("history", "--benchmarks"))
        self.invoke("diff", "B1", "B1", code=2)

    def test_warmup_capture_launch_and_interrupt_failures(self):
        failures = [(self.sample(1, status=4), 4, "child"),
                    (self.sample(1, errors=["pipe failed"]), 2, "capture"),
                    (OSError("missing executable"), 2, "launch"),
                    (KeyboardInterrupt(), 130, "interrupted")]
        for index, (failure, code, kind) in enumerate(failures, start=1):
            with self.subTest(kind=kind), patch("rundelta.cli.execute", side_effect=[failure]) as runner:
                output = self.invoke("benchmark", "--warmup", "2", "--runs", "3",
                                     "--", *self.command, code=code)
                runner.assert_called_once()
                self.assertIn("Warmup run 1 of 2 failed", output)
                self.assertNotIn("median", output)
                with History(read_only=True) as db:
                    series = db.get_benchmark(index)
                    self.assertEqual(series["samples"], [])
                    self.assertEqual(series["failure"]["kind"], kind)
                    self.assertEqual(series["status"], code)

    def test_interruptions_preserve_only_completed_measurements(self):
        cases = [
            ("warmup", [self.sample(9), KeyboardInterrupt()], [], 2),
            ("measured", [self.sample(9), self.sample(8), self.sample(7),
                          self.sample(0.25), KeyboardInterrupt()], [0.25], 5),
        ]
        for number, (phase, results, expected, attempts) in enumerate(cases, start=1):
            with self.subTest(phase=phase):
                with patch("rundelta.cli.execute", side_effect=results) as runner:
                    output = self.invoke("benchmark", "--warmup", "3", "--runs", "3",
                                         "--", *self.command, code=130)
                    self.assertEqual(runner.call_count, attempts)
                    for call in runner.call_args_list:
                        self.assertEqual(call.args, (self.command,))
                        self.assertEqual(call.kwargs, {"live": False})
                self.assertIn(f"{phase.capitalize()} run 2 of 3 failed (Interrupted)", output)
                self.assertIn(f"Stopped after {attempts} execution attempts", output)
                self.assertIn(f"Saved B{number}  incomplete ({len(expected)} successful measurements)", output)
                self.assertNotIn("median", output)
                with History(read_only=True) as db:
                    series = db.get_benchmark(number)
                    self.assertEqual(series["argv"], self.command)
                    self.assertEqual(series["warmup"], 3)
                    self.assertEqual(series["runs"], 3)
                    self.assertEqual(series["samples"], expected)
                    self.assertEqual(series["status"], 130)
                    self.assertEqual(series["failure"], {
                        "phase": phase, "index": 2, "attempts": attempts,
                        "kind": "interrupted", "error": "Interrupted",
                    })
                    self.assertEqual(list(db.list_runs()), [])
                with self.assertRaisesRegex(ValueError, "Cannot summarize an incomplete"):
                    statistics(series)
                with self.assertRaisesRegex(ValueError, "Cannot summarize an incomplete"):
                    spread(series)

        with patch("rundelta.cli.execute", return_value=self.sample(1)) as runner:
            self.invoke("benchmark", "--runs", "1", "--", *self.command)
            runner.assert_called_once()
        history = Path(".rundelta/history.sqlite3")
        before = history.read_bytes()
        with patch("rundelta.cli.execute") as runner:
            for incomplete in ("B1", "B2"):
                for left, right in ((incomplete, "B3"), ("B3", incomplete)):
                    output = self.invoke("diff", left, right, code=2)
                    self.assertIn("Cannot compare incomplete benchmark series", output)
                    self.assertNotIn("Median wall time:", output)
            runner.assert_not_called()
        self.assertEqual(history.read_bytes(), before)

    def test_zero_and_large_finite_timing_samples(self):
        # Keep expected values independent of statistics.median and of real
        # process timing. The single maximum finite value must survive JSON
        # serialization, and the even large pair has a representable mean.
        cases = [
            ([0.0], (0.0, 0.0, 0.0), "spread n/a"),
            ([sys.float_info.max], (sys.float_info.max,) * 3, "spread n/a"),
            ([0.0, 4.0, 0.0, 2.0], (1.0, 0.0, 4.0), "min 0.000 s  max 4.000 s"),
            ([1e100, 3e100], (2e100, 1e100, 3e100),
             f"min {1e100:.3f} s  max {3e100:.3f} s"),
        ]
        for number, (samples, expected, expected_spread) in enumerate(cases, start=1):
            with self.subTest(samples=samples):
                with patch("rundelta.cli.execute",
                           side_effect=[self.sample(value) for value in samples]) as runner:
                    output = self.invoke("benchmark", "--runs", str(len(samples)),
                                         "--", *self.command)
                    self.assertEqual(runner.call_count, len(samples))
                self.assertIn(f"Saved B{number}  median {expected[0]:.3f} s  {expected_spread}", output)
                with History(read_only=True) as db:
                    series = db.get_benchmark(number)
                self.assertEqual(series["samples"], samples)
                self.assertEqual(series["status"], 0)
                self.assertIsNone(series["failure"])
                self.assertEqual(statistics(series), expected)
                self.assertEqual(spread(series), expected_spread)

    def test_saved_series_diff_is_read_only(self):
        with patch("rundelta.cli.execute", side_effect=[self.sample(0.12), self.sample(0.09),
                                                       self.sample(0)]) as runner:
            for _ in range(3):
                self.invoke("benchmark", "--runs", "1", "--", *self.command)
            self.assertEqual(runner.call_count, 3)
        path = Path(".rundelta/history.sqlite3")
        data = path.read_bytes()
        Path(".rundelta/.gitignore").unlink()
        with patch("rundelta.cli.execute") as runner:
            after = self.invoke("diff", "B1", "B2")
            before = self.invoke("diff", "B2", "B1")
            zero = self.invoke("diff", "B3", "B1")
            runner.assert_not_called()
        self.assertIn("0.120 s -> 0.090 s (-25.0%)", after)
        self.assertIn("0.090 s -> 0.120 s (+33.3%)", before)
        self.assertIn("0.000 s -> 0.120 s (+0.12 s)", zero)
        self.assertIn("spread n/a", after)
        self.assertEqual(path.read_bytes(), data)
        self.assertFalse(Path(".rundelta/.gitignore").exists())

    def test_warns_about_different_commands_and_counts(self):
        with patch("rundelta.cli.execute", side_effect=[self.sample(1)] * 4):
            self.invoke("benchmark", "--runs", "1", "--", *self.command)
            self.invoke("benchmark", "--warmup", "1", "--runs", "2",
                        "--", sys.executable, "-V")
        with patch("rundelta.cli.execute") as runner:
            output = self.invoke("diff", "B1", "B2")
            runner.assert_not_called()
        self.assertIn("0 warmup + 1 measured", output)
        self.assertIn("1 warmup + 2 measured", output)
        self.assertIn("different commands or counts", output)

    def test_empty_and_legacy_history_remain_read_only(self):
        self.assertIn("No benchmarks here yet", self.invoke("history", "--benchmarks"))
        self.invoke("diff", "B1", "B2", code=2)
        self.assertFalse(Path(".rundelta").exists())

        self.invoke("record", "--quiet", "--", *self.command)
        path = Path(".rundelta/history.sqlite3")
        # Simulate a database made with an earlier release.
        with sqlite3.connect(path) as db:
            db.execute("DROP TABLE benchmarks")
        db.close()
        before = path.read_bytes()
        self.assertIn("No benchmarks here yet", self.invoke("history", "--benchmarks"))
        self.assertIn("No benchmark B1", self.invoke("diff", "B1", "B2", code=2))
        self.assertEqual(path.read_bytes(), before)
        with patch("rundelta.cli.execute", return_value=self.sample(1)):
            self.invoke("benchmark", "--runs", "1", "--", *self.command)
        with History(read_only=True) as db:
            self.assertEqual(db.baseline("default")["id"], 1)
            self.assertEqual(db.get_benchmark(1)["samples"], [1])

    def test_invalid_arguments_do_not_execute_or_create_history(self):
        for args in [
            ["benchmark", "--", *self.command],
            ["benchmark", "--runs", "0", "--", *self.command],
            ["benchmark", "--runs", "-1", "--", *self.command],
            ["benchmark", "--runs", "1.5", "--", *self.command],
            ["benchmark", "--runs", "1", "--warmup", "-1", "--", *self.command],
            ["benchmark", "--runs", "1"],
            ["benchmark", "--runs", "1", "--"],
            ["diff", "B1", "2"], ["diff", "1", "B2"], ["diff", "B0", "B2"],
            ["diff", "B-1", "B2"], ["diff", "B" + str(2**63), "B2"],
            ["diff", "B1", "B2", "--json", "results.json"],
            ["diff", "B1", "B2", "--max-slowdown", "5"],
            ["diff", "B1", "B2", "--fail-on-change"],
        ]:
            with self.subTest(args=args), patch("rundelta.cli.execute") as runner:
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as result:
                    main(args)
                self.assertEqual(result.exception.code, 2)
                runner.assert_not_called()
                self.assertFalse(Path(".rundelta").exists())


if __name__ == "__main__":
    unittest.main()
