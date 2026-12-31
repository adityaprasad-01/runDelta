# Benchmark series and failure recovery

Use runDelta's benchmark command to measure a repeatable task several times
rather than drawing a conclusion from a single run. These examples require
runDelta with benchmark support and Python on your PATH.

## Choose a safe command

Start in a fresh, empty temporary directory, not in a working project.
The examples use only synthetic data and no network access. Every warmup
and measured execution uses the same working directory. runDelta does not
reset files between calls or roll back writes on failure. Avoid commands
that delete files, send messages or requests, modify shared state, or require
interactive input. Make sure the command also waits for its children to exit.

## Collect and compare two series

Run the same harmless Python calculation twice with the same counts:

```sh
rundelta benchmark --warmup 1 --runs 3 -- python -c "sum(range(10000))"
rundelta benchmark --warmup 1 --runs 3 -- python -c "sum(range(10000))"
rundelta history --benchmarks --limit 2
rundelta diff B1 B2
```

Each series launches Python four times. The first execution is a warmup:
its wall time is discarded, but any side effects remain. The next three
successful wall times become the measured samples. The terminal shows
these times and saves the series with a benchmark ID. History lists the
newest entries first; use the actual saved IDs if they differ from B1
and B2. The history and diff commands read saved results without rerunning
the program or changing a recorded baseline.

The median is the middle of the three sorted wall times, calculated before
rounding for display. The minimum and maximum give the observed range,
not an uncertainty estimate; a wide range suggests noisy measurements.
With an even sample count the median is the mean of the middle pair;
with one sample the median is that sample and spread is unavailable.
Wall time includes process startup.

The diff shows the first series as Before and the second as After. A
negative median change means the second series was faster in these
observations; a positive change means it was slower. It uses a percentage
when the first median is nonzero and an absolute difference when it is
zero. Similar medians and overlapping ranges do not establish a performance
win. Keep the command, counts and environment comparable; runDelta warns
if the command or counts differ.

## Observe and recover from a failed series

This synthetic command persists a local counter and exits 7 on its third
invocation. The first warmup sets the counter to 1, the first measured
execution sets it to 2, and the second measured execution fails at 3.

```sh
rundelta benchmark --warmup 1 --runs 3 -- python -c "from pathlib import Path; import sys; p = Path('attempts.txt'); n = int(p.read_text()) + 1 if p.exists() else 1; p.write_text(str(n)); sys.exit(7 if n == 3 else 0)"
```

The series exits 7 (the child exit code), stops after three attempts, and
saves B3 as incomplete with one successful measurement out of three
requested. There is no median, no automatic retry, and no fourth launch.
For launch or capture errors the benchmark exits 2; for an interruption
it exits 130. In Bash, check the status immediately after the failed
benchmark with:

```sh
echo $?
```

Then inspect the counter and saved history:

```sh
python -c "from pathlib import Path; print(Path('attempts.txt').read_text())"
rundelta history --benchmarks --limit 3
rundelta diff B1 B3
echo $?
```

The counter prints 3, history marks B3 incomplete with `1/3` samples and
median `n/a`, and diff rejects the incomplete series with status 2.
Partial samples are not a completed benchmark.

Fix the failing command or start again with a command whose state is
known. In this example, reuse the stateless calculation to recover
without touching the counter:

```sh
rundelta benchmark --warmup 1 --runs 3 -- python -c "sum(range(10000))"
rundelta diff B1 B4
```

The successful retry creates a separate complete series B4; the incomplete
B3 remains available for diagnosis. The counter file still exists until
you clean up the temporary directory. Review saved command arguments
before sharing history; even failed series may contain sensitive arguments.
