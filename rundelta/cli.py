"""Command-line interface for runDelta."""

import argparse
import json
import math
import os
import shlex
import sqlite3
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .artifacts import snapshot, validate
from .benchmark import collect, spread, statistics
from .compare import changes, delta, measurements, value
from .report import check_json_path, check_report_path, write_json, write_markdown, write_report
from .runner import execute
from .store import History


COLORS = {"added": 32, "removed": 31, "changed": 33, "+": 32, "-": 31}


def command_line(argv):
    return subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)


def parse(args):
    parser = argparse.ArgumentParser(prog="rundelta", description="Compare command executions.")
    try:
        release = version("rundelta-cli")
    except PackageNotFoundError:
        release = "unknown"
    parser.add_argument("--version", action="version", version=f"%(prog)s {release}")
    commands = parser.add_subparsers(dest="action", required=True)
    suffix = " [options] -- PROGRAM [ARGS ...]"
    record = commands.add_parser("record", help="save a baseline", usage="%(prog)s" + suffix)
    compare = commands.add_parser("compare", help="run against a saved baseline",
                                  usage="%(prog)s [options] [-- PROGRAM [ARGS ...]]")
    for sub in (record, compare):
        sub.add_argument("--name", default="default", help="baseline name (default: default)")
        sub.add_argument("--quiet", action="store_true", help="capture without streaming")
    record.add_argument("--watch", action="append", default=[], metavar="PATH",
                        help="output file or directory to snapshot (repeatable)")
    record.add_argument("--metrics", help="JSON file of named numeric results")
    history = commands.add_parser("history", help="list saved runs")
    history.add_argument("--limit", type=int, metavar="N", help="show only the N newest entries")
    history.add_argument("--benchmarks", action="store_true", help="list saved benchmark series")
    benchmark = commands.add_parser("benchmark", help="measure repeated executions explicitly",
                                    usage="%(prog)s --runs N [--warmup N] -- PROGRAM [ARGS ...]")
    benchmark.add_argument("--runs", type=int, required=True, metavar="N",
                           help="number of measured executions (positive)")
    benchmark.add_argument("--warmup", type=int, default=0, metavar="N",
                           help="number of discarded warmups (default: 0)")
    diff = commands.add_parser("diff", help="compare saved runs or benchmark series without rerunning")
    diff.add_argument("before")
    diff.add_argument("after")
    for sub in (compare, diff):
        sub.add_argument("--color", choices=("auto", "always", "never"), default="auto",
                         help="color comparison output (default: auto, respects NO_COLOR)")
        sub.add_argument("--html", type=Path, help="write a standalone HTML report")
        sub.add_argument("--markdown", type=Path, metavar="PATH",
                         help="write a compact Markdown comparison to a .md file")
        sub.add_argument("--json", type=Path, metavar="PATH",
                         help="write a versioned JSON comparison to a .json file")
        sub.add_argument("--fail-on-change", action="store_true",
                         help="fail if output, files, metrics or exit status differ")
        sub.add_argument("--max-slowdown", type=float, metavar="PERCENT",
                         help="fail if wall time increases by more than this percentage")

    split = args.index("--") if "--" in args else len(args)
    opts = parser.parse_args(args[:split])
    opts.argv = args[split + 1:]
    if opts.action in ("record", "benchmark") and not opts.argv:
        parser.error(f"{opts.action} requires a command after --")
    if split < len(args) and (not opts.argv or opts.action not in ("record", "compare", "benchmark")):
        parser.error("unexpected or empty command after --")
    if not getattr(opts, "name", "default").strip():
        parser.error("baseline name cannot be empty")
    if opts.action == "history" and opts.limit is not None and not 1 <= opts.limit < 2**63:
        history.error("--limit must be a positive integer no greater than 9223372036854775807")
    if opts.action == "benchmark":
        if opts.runs < 1:
            benchmark.error("--runs must be positive")
        if opts.warmup < 0:
            benchmark.error("--warmup must be nonnegative")
    if opts.action == "diff":
        kinds = []
        for name in ("before", "after"):
            raw = getattr(opts, name)
            is_series = raw.startswith("B")
            token = raw[1:] if is_series else raw
            try:
                if is_series and (not token.isascii() or not token.isdecimal()):
                    raise ValueError
                number = int(token)
            except ValueError:
                number = 0
            if not 1 <= number < 2**63:
                diff.error(f"{name} must be a positive integer run ID or benchmark ID (e.g. B1), "
                           "no greater than 9223372036854775807")
            setattr(opts, name, number)
            kinds.append(is_series)
        if kinds[0] != kinds[1]:
            diff.error("cannot mix run IDs and benchmark IDs")
        opts.benchmark_diff = kinds[0]
        if opts.benchmark_diff and (opts.html or opts.markdown or opts.json or opts.fail_on_change
                                    or opts.max_slowdown is not None or opts.color != "auto"):
            diff.error("report, color and comparison-check options are not supported for benchmark series")
    limit = getattr(opts, "max_slowdown", None)
    if limit is not None and (limit < 0 or not math.isfinite(limit)):
        parser.error("--max-slowdown must be finite and nonnegative")
    return opts


def show_history(db, limit=None):
    print(" ID   Started (UTC)         Exit    Time   Baseline   Command")
    has_runs = False
    for number, started, status, elapsed, argv, name in db.list_runs(limit):
        has_runs = True
        print(f"{number:>3}   {started[:19]}  {status:>4}  {elapsed:6.3f}s  "
              f"{name or '-':10} {command_line(json.loads(argv))}")
    if not has_runs:
        print("No runs here yet. Try rundelta record -- python --version", file=sys.stderr)


def run_benchmark(opts, db):
    total = opts.warmup + opts.runs
    print(f"Will run {command_line(opts.argv)} {total} times "
          f"({opts.warmup} warmup + {opts.runs} measured).", flush=True)
    print("All executions share this directory and may overwrite files.", flush=True)
    series = collect(opts.argv, opts.warmup, opts.runs, execute)
    number = db.save_benchmark(series)
    if series["failure"]:
        failure = series["failure"]
        count = opts.warmup if failure["phase"] == "warmup" else opts.runs
        print(f"{failure['phase'].capitalize()} run {failure['index']} of {count} failed "
              f"({failure['error']}). Stopped after {failure['attempts']} execution attempts.",
              file=sys.stderr)
        print(f"Saved B{number}  incomplete ({len(series['samples'])} successful measurements)")
    else:
        samples = "  ".join(f"{sample:.3f}" for sample in series["samples"])
        middle, _, _ = statistics(series)
        print(f"Measured wall times: {samples} s")
        print(f"Saved B{number}  median {middle:.3f} s  {spread(series)}")
    return series["status"]


def show_benchmark_history(db, limit=None):
    print(" ID   Started (UTC)         Status     Samples   Median       Command")
    has_series = False
    for series in db.list_benchmarks(limit):
        has_series = True
        complete = not series["failure"]
        middle = f"{statistics(series)[0]:.3f} s" if complete else "n/a"
        status = "complete" if complete else "incomplete"
        count = f"{len(series['samples'])}/{series['runs']}"
        print(f"B{series['id']:<4} {series['started'][:19]}  {status:10} {count:>9}  "
              f"{middle:>10}   {command_line(series['argv'])}")
    if not has_series:
        print("No benchmarks here yet. Try rundelta benchmark --runs 3 -- python --version",
              file=sys.stderr)


def show_benchmark_diff(before, after):
    if before["failure"] or after["failure"]:
        raise ValueError("Cannot compare incomplete benchmark series")
    for series in (before, after):
        print(f"B{series['id']}  {command_line(series['argv'])} "
              f"({series['warmup']} warmup + {series['runs']} measured)")
    old, _, _ = statistics(before)
    new, _, _ = statistics(after)
    print(f"Median wall time: {value(old, 's')} -> {value(new, 's')} ({delta(old, new, 's')})")
    print(f"Before: {spread(before)}")
    print(f"After:  {spread(after)}")
    if any(before[key] != after[key] for key in ("argv", "warmup", "runs")):
        print("Warning: these benchmarks used different commands or counts.", file=sys.stderr)
    return 0


def show_diff(opts, before, after):
    use_color = opts.color == "always" or (
        opts.color == "auto" and sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    )

    def style(text, key):
        if use_color and key in COLORS:
            return f"\x1b[{COLORS[key]}m{text}\x1b[0m"
        return text

    items = changes(before, after)
    for run in (before, after):
        print(f"#{run['id']}  {command_line(run['argv'])}  "
              f"(exit {run['status']}, git {run['git'] or 'n/a'})")
    print(f"\n{'Measurement':<22} {'Before':>14} {'After':>14} {'Change':>14}")
    for title, unit, old, new in measurements(before, after):
        print(f"{title:<22} {value(old, unit):>14} {value(new, unit):>14} "
              f"{delta(old, new, unit):>14}")
    print(f"\n{len(items)} output, file or exit changes")
    for change in items[:20]:
        label = style(f"{change.state:8}", change.state)
        summary, *lines = change.detail.splitlines()
        print(f"  {label} {change.name}  {summary}")
        for line in lines[:12]:
            print("    " + style(line[:180], line[:1]))
    if len(items) > 20:
        print(f"  ... {len(items)-20} more. Use --html for all changes.")
    if before["watch"] != after["watch"] or before["metrics_path"] != after["metrics_path"]:
        print("Warning: these runs used different capture settings.", file=sys.stderr)
    if opts.html:
        write_report(opts.html, before, after, items)
        print(f"Report: {opts.html}")
    if opts.markdown:
        write_markdown(opts.markdown, before, after, items)
        print(f"Summary: {opts.markdown}")
    if opts.json:
        write_json(opts.json, before, after, items)
        print(f"JSON summary: {opts.json}")
    failed = False
    if opts.fail_on_change and (items or before["metrics"] != after["metrics"]):
        print("Check failed: results changed.", file=sys.stderr)
        failed = True
    if opts.max_slowdown is not None:
        if after["elapsed"] > before["elapsed"] * (1 + opts.max_slowdown / 100):
            print("Check failed: slowdown exceeded limit.", file=sys.stderr)
            failed = True
    return int(failed)


def dispatch(opts, db):
    if getattr(opts, "html", None):
        check_report_path(opts.html)
    if getattr(opts, "markdown", None):
        check_report_path(opts.markdown, markdown=True)
    if getattr(opts, "json", None):
        check_json_path(opts.json)
    if opts.action == "history":
        if opts.benchmarks:
            show_benchmark_history(db, opts.limit)
        else:
            show_history(db, opts.limit)
        return 0
    if opts.action == "benchmark":
        return run_benchmark(opts, db)
    if opts.action == "diff":
        if opts.benchmark_diff:
            return show_benchmark_diff(db.get_benchmark(opts.before), db.get_benchmark(opts.after))
        before, after = db.get(opts.before), db.get(opts.after)
        result = show_diff(opts, before, after)
        if before["errors"] or after["errors"]:
            print("Incomplete capture in selected runs.", file=sys.stderr)
            return 2
        return result

    recording = opts.action == "record"
    before = None if recording else db.baseline(opts.name)
    watch = opts.watch if recording else before["watch"]
    metrics = opts.metrics if recording else before["metrics_path"]
    watch = list(dict.fromkeys(validate(path) for path in watch))
    metrics = validate(metrics) if metrics else None
    argv = opts.argv or before["argv"]
    print(f"Running {command_line(argv)}", flush=True)
    run = execute(argv, live=not opts.quiet)
    snapshot(run, watch, metrics)
    if watch and not run["files"]:
        print("Warning: no files matched the watch list.", file=sys.stderr)
    run["id"] = db.save(run, opts.name if recording else None)
    print(f"\nSaved #{run['id']}  exit {run['status']}  {run['elapsed']:.3f}s  "
          f"{len(run['files'])} watched files")
    for error in run["errors"]:
        print(f"Capture error: {error}", file=sys.stderr)
    result = 0
    if recording:
        if run["status"] or run["errors"]:
            print("Baseline unchanged.", file=sys.stderr)
        else:
            print(f"Baseline '{opts.name}' set to #{run['id']}.")
    else:
        result = show_diff(opts, before, run)
    status = run["status"]
    return (128 - status if status < 0 else status) or (2 if run["errors"] else result)


def main(args=None):
    opts = parse(sys.argv[1:] if args is None else args)
    # Redirected Windows consoles can use a legacy encoding for Unicode paths.
    if hasattr(sys.stdout, "reconfigure") and sys.stdout.errors == "strict":
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        with History(read_only=opts.action in ("history", "diff")) as db:
            return dispatch(opts, db)
    except (OSError, ValueError, sqlite3.Error, OverflowError) as exc:
        print(f"rundelta: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
