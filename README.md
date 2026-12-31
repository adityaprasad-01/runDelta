# ![runDelta](https://raw.githubusercontent.com/adityaprasad-01/runDelta/main/assets/banner.svg)

[![Tests on main](https://github.com/adityaprasad-01/runDelta/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/adityaprasad-01/runDelta/actions/workflows/tests.yml)
[![PyPI version](https://img.shields.io/pypi/v/rundelta-cli)](https://pypi.org/project/rundelta-cli/)
[![Download from PyPI](https://img.shields.io/badge/download-PyPI-147c67)](https://pypi.org/project/rundelta-cli/#files)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3868a6?logo=python&logoColor=white)](https://github.com/adityaprasad-01/runDelta/blob/main/pyproject.toml)
[![Windows, macOS and Linux](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-5651b4)](https://github.com/adityaprasad-01/runDelta/blob/main/.github/workflows/tests.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-147c67)](https://github.com/adityaprasad-01/runDelta/blob/main/LICENSE)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-147c67)](https://github.com/adityaprasad-01/runDelta/blob/main/CONTRIBUTING.md)

**Did your code get faster? Did the output change?** Record a command, edit your code and run it again. runDelta compares time, memory, terminal output, files and custom metrics in your terminal or an offline HTML report.

Install [`rundelta-cli` from PyPI](https://pypi.org/project/rundelta-cli/) with Python 3.10 or newer.

```sh
python -m pip install --upgrade rundelta-cli
rundelta --version
```

## Quick start

Try a comparison in an empty directory. These two commands use only Python and runDelta.

```sh
rundelta record -- python -c "print(1)"
rundelta compare --html report.html --markdown summary.md -- python -c "print(2)"
```

Open `report.html` to see the change from `1` to `2` in standard output. Use `summary.md` to share the measurements in a pull request. Run `rundelta history --limit 2` to find the IDs of both runs.

[Orders demo](#try-it-with-the-included-example) · [Commands](#everyday-workflow) · [Automated checks](#automated-checks) · [Roadmap](https://github.com/adityaprasad-01/runDelta/blob/main/ROADMAP.md) · [Changelog](https://github.com/adityaprasad-01/runDelta/blob/main/CHANGELOG.md) · [Contributing](https://github.com/adityaprasad-01/runDelta/blob/main/CONTRIBUTING.md)

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="https://raw.githubusercontent.com/adityaprasad-01/runDelta/main/docs/preview.png">
  <img src="https://raw.githubusercontent.com/adityaprasad-01/runDelta/main/docs/demo.gif" alt="runDelta records a baseline, compares a second implementation and shows that both produced identical CSV files. Wall time fell from 0.558 to 0.168 seconds in this run." width="100%">
</picture>

The [orders demo](https://github.com/adityaprasad-01/runDelta/blob/main/examples/orders.py) counts 120,000 orders for 300 customers. Switching to Python's `Counter` cut the work from **300 passes to one**. The progress message changed, but `totals.csv` matched byte for byte. Timings reflect a single run on one machine.

<details>
<summary>View the HTML report screenshot</summary>

![runDelta report with before-and-after measurements and the stdout diff](https://raw.githubusercontent.com/adityaprasad-01/runDelta/main/docs/preview.png)

</details>

## Try it with the included example

To reproduce the animation, clone the repository for the example script. Use the same environment where you installed runDelta.

```sh
git clone https://github.com/adityaprasad-01/runDelta.git
cd runDelta
```

**Record the baseline.** The first version scans the full order list once per customer.

```sh
rundelta record --name orders --watch demo-output --metrics demo-output/metrics.json -- python examples/orders.py before
```

**Compare the single-pass version.** The named baseline keeps the same watch list and metrics for each comparison.

```sh
rundelta compare --name orders --html report.html -- python examples/orders.py after
```

Open `report.html` in your browser. Expand `stdout` and `metrics.json` to inspect the changes. Only changed files appear in the list, so you should see no entry for `totals.csv`.

## Everyday workflow

Already have both runs? [Compare saved runs with `rundelta diff`](docs/saved-runs.md) without rerunning either command.

To check a refactor, record the current version of your own command. After editing the code, use `compare` to rerun it with the same arguments.

```sh
rundelta record -- python train.py
# Edit train.py
rundelta compare --html report.html
```

| Command | Effect |
| --- | --- |
| `rundelta record -- PROGRAM ARGS` | Run a command and set the default baseline on success |
| `rundelta compare` | Run the baseline's saved command again in the current environment |
| `rundelta compare -- PROGRAM ARGS` | Compare a different command against that baseline |
| `rundelta history` | List saved run IDs, times, exit codes, baseline names and commands |
| `rundelta history --limit 5` | Show only the five most recent runs, newest first |
| `rundelta diff 1 3 --html review.html` | Compare two IDs from history without executing either command |

Use `--name NAME` with both record and compare to maintain independent baselines. A new successful record moves the named baseline. Older runs remain in history. Comparisons and failed recordings leave the baseline in place.

Place runDelta options before `--`. Everything after it belongs to your program. runDelta launches the executable directly. For pipelines and shell built-ins, put your commands in a script and run the script with its interpreter. Use `--quiet` on record or compare to suppress live child output while still capturing it.

### Terminal colors

`compare` and `diff` highlight change labels and the `+` and `-` lines in a diff. The default, `--color auto`, uses color only when stdout is a terminal and `NO_COLOR` is unset or empty.

Use `rundelta compare --color never` for plain text or `rundelta diff 1 2 --color always` to keep color in a pipe. Both override `NO_COLOR`. The setting only affects runDelta's comparison output. It leaves your program's output, saved runs, HTML reports and Markdown summaries alone.

<details>
<summary>View a terminal diff from the orders example</summary>

![The orders example changes the stdout message and reduces passes from 300 to 1, with removed lines in red and added lines in green.](https://raw.githubusercontent.com/adityaprasad-01/runDelta/main/docs/terminal-colors.png)

</details>

## Files and experiment metrics

```sh
rundelta record --watch results --watch predictions.csv --metrics scores.json -- python evaluate.py
rundelta compare --html evaluation.html
```

- Repeat `--watch` for project-relative files or directories. runDelta snapshots their final state after each command. Missing files count as absent. The command is responsible for refreshing outputs, so remove stale data in your own workflow. Keep reports outside watched directories.
- runDelta compares full byte digests. It formats JSON with sorted keys and CSV as arrays of fields for review. Formatting-only differences still count as changes. Binary data with null bytes in the preview gets a size summary.
- Use `--metrics` for a flat JSON object of finite numbers, for example `{"accuracy": 0.934, "loss": 0.12}`. Custom deltas are absolute. A change from 0.91 to 0.93 appears as +0.02.
- Compare inherits the capture settings of its baseline. To change them, record a new baseline. An incomplete capture cannot set a baseline.

## Automated checks

```sh
rundelta record --watch results -- python evaluate.py
rundelta compare --fail-on-change --max-slowdown 20 --html check.html
```

Use a deterministic command for output checks. Timestamps and random progress messages also count as differences.

### Try a failing output check

Run these commands in a temporary directory with runDelta installed.
The name `demo` keeps the default baseline untouched.

```sh
rundelta record --name demo -- python -c "print(1)"
rundelta compare --name demo --fail-on-change
rundelta compare --name demo --fail-on-change -- python -c "print(2)"
```

The first comparison replays the recorded command. Its output still matches,
so runDelta exits 0. The second command prints `2` instead of `1`. Python
exits successfully, but `--fail-on-change` makes runDelta exit 1 because
stdout changed. Check the status immediately after each comparison with
`echo $?` in Bash or `$LASTEXITCODE` in PowerShell.

Comparing leaves the original output in `demo`. Run the first comparison
again and it should still pass.

### Exit codes

| Condition | Exit status |
| --- | --- |
| Successful command and all enabled checks pass | 0 |
| `--fail-on-change` finds changed streams, files, metrics or exit code | 1 |
| `--max-slowdown 20` finds a wall time increase greater than 20% | 1 |
| Invalid arguments, missing baseline or incomplete capture | 2 |
| Program exits with an error during record or compare | Program exit code takes precedence over checks |

## Markdown summaries

For a pull request, write a compact Markdown summary instead of sharing command arguments
or captured output. It lists the numeric measurements (including custom metric names and
values) and counts changed outputs, files and exit codes. Review the metric names and values
before sharing. Keep the summary outside watched directories. An existing `.md` file is
only replaced if it is a generated runDelta summary.

```sh
rundelta compare --markdown summary.md --fail-on-change
rundelta diff 1 2 --markdown summary.md
```

Check above the table for warnings about incomplete capture or different watch lists or metrics paths. If capture was incomplete, a zero change count can miss differences.

A failing check still writes the summary. Both `--fail-on-change` and `--max-slowdown` also work with `diff`. Without checks, a read-only diff of two complete snapshots returns success even if the original commands failed.

## JSON summaries for CI

Use `--json` to export a versioned, machine-readable summary without parsing the
terminal table. Both commands can also write HTML and Markdown reports, and a
failing comparison check still writes the JSON summary.

```sh
rundelta compare --json results.json --fail-on-change
rundelta diff 1 2 --json results.json
```

Version 1 has this structure (illustrative values):

```json
{
  "schema_version": 1,
  "format": "rundelta-summary",
  "before": {"run_id": 1, "exit_code": 0},
  "after": {"run_id": 2, "exit_code": 0},
  "measurements": {
    "wall_time": {"unit": "s", "before": 2.0, "after": 1.5, "delta": -0.5, "delta_percent": -25.0},
    "cpu_time": {"unit": "s", "before": null, "after": 0.3, "delta": null, "delta_percent": null},
    "peak_rss": {"unit": "MiB", "before": 0.0, "after": 12.0, "delta": 12.0, "delta_percent": null}
  },
  "custom_metrics": {
    "probes": {"before": 10, "after": 4, "delta": -6}
  },
  "changes": {"streams": 1, "files": 0, "custom_metrics": 1, "exit_codes": 0},
  "warnings": {"capture_incomplete": false, "capture_settings_differ": false}
}
```

- `before` and `after` describe the original runs, not the CLI check exit status.
- Measurements use seconds and MiB. The absolute `delta` is after minus before;
  `delta_percent` is 100 times the absolute delta divided by the before value.
  Missing samples and undefined deltas are JSON `null`. If the before value is
  zero, the absolute delta is still available, but the percentage is `null`.
  Floating-point deltas outside the finite numeric range are also `null`.
- Custom metrics retain their names and numeric values, with absolute deltas only.
  A metric missing from either run has a `null` sample and delta.
- Each count includes changed, added or removed entries of its kind; the exit
  code count is zero or one. Capture warnings flag missing information or
  different watch lists or metrics paths, so zero changes need not mean equality.

The summary does not contain commands, file paths, captured contents, error
messages or stream previews. Review custom metric names and values before
sharing. Keep the summary outside watched directories. Only `.json` files are
accepted, and an existing file is replaced only if it has the runDelta summary
format marker and the supported schema version. Symbolic links are rejected.

## Repeated benchmarks

A single execution can be noisy. Run an explicit benchmark series to compare
median wall times across repeated executions.

```sh
rundelta benchmark --warmup 1 --runs 5 -- python --version
rundelta benchmark --warmup 1 --runs 5 -- python --version
rundelta history --benchmarks --limit 2
rundelta diff B1 B2
```

The first command runs the program **six times**: one discarded warmup and
five measured executions. `--runs` is required and positive; `--warmup`
defaults to zero. runDelta prints the total count and a warning before the
first launch. Use only safe, repeatable commands, preferably in a disposable
directory. All executions share the same working directory, and any files
written by the program remain in place.

A completed series prints measured wall times, the median of the unrounded
measurements and the observed minimum and maximum. With one sample the
median is its wall time and the spread is unavailable. Child output is
captured without streaming, but the series stores only the command,
counts, timings and outcome; watched-file snapshots and custom metrics
are not part of benchmark series.

The first failed warmup or measurement stops the series. It is saved as
incomplete without a median, and returns the child exit code, 2 for
launch/capture errors, or 130 if interrupted. There are no automatic retries.

Benchmark history is separate from normal run history and uses IDs such as
`B1` and `B2`; it never replaces named baselines. Existing `record` and
`compare` commands remain single-run. The history and diff commands do not
re-execute programs. Benchmark diffs show both commands, their counts, the
median change and observed ranges, warning if commands or counts differ.
They reject incomplete series, mixed run/benchmark IDs and report or
comparison-check options (including `--json` and `--max-slowdown`).
When the earlier median is zero, the change is an absolute time difference
instead of a percentage. Follow the [benchmark walkthrough](docs/benchmark-guide.md)
for safe examples, interpreting ranges and recovering from failures, or see
the [benchmark design](docs/benchmarks.md).

## Storage and measurement limits

runDelta stores SQLite history in `.rundelta/` under the current directory. The database includes command arguments, Git HEAD when available, output previews, watched file previews and custom metrics. A Git revision does not capture uncommitted changes. Only replay commands from trusted histories. Review reports before sharing them, as commands and output may contain private data.

- The preview limit is 32 KiB per file or stream. runDelta hashes the complete content. Large inline diffs are abbreviated. At most 500 files and a 64 KiB metrics file are supported per run.
- Wall time includes process startup and excludes artifact scanning. runDelta samples CPU time and resident memory across the visible process tree at roughly 25 ms intervals. Short-lived children and memory spikes may be missed. Shared memory may count more than once. Missing samples display as `n/a`.
- Each run is one observation. Repeat measurements under similar conditions before drawing performance conclusions. Prefer noninteractive commands that wait for their children to finish.

## Development

To work on the source code, run these commands from the repository root in a separate virtual environment.

```sh
python -m pip install -e .
python -m unittest discover -v
```

The [implementation plan](https://github.com/adityaprasad-01/runDelta/blob/main/docs/PLAN.md) explains the workflow and component boundaries. GitHub Actions runs the tests and example on Windows, macOS and Linux. The only runtime dependency is psutil.

## Community

Start with the [contributor guide](https://github.com/adityaprasad-01/runDelta/blob/main/CONTRIBUTING.md) and [code of conduct](https://github.com/adityaprasad-01/runDelta/blob/main/CODE_OF_CONDUCT.md). For sensitive issues, follow the [security policy](https://github.com/adityaprasad-01/runDelta/blob/main/SECURITY.md).
