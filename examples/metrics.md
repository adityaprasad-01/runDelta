# Count search probes with a custom metric

[metrics.py](metrics.py) searches the sorted numbers 1 through 15 for 15.
A probe is one item inspected. Unlike elapsed time, this count stays the same
across runs for each strategy.

With runDelta installed, run these commands from the repository root in a
fresh checkout. The script overwrites `metrics.json` in the current directory.

```sh
rundelta record --metrics metrics.json -- python examples/metrics.py linear
rundelta compare -- python examples/metrics.py binary
```

Both commands print `Found 15 at index 14` from the script. Linear search reads
all 15 items and writes `{"probes": 15}`. Binary search inspects 8, 12, 14 and 15,
then writes `{"probes": 4}`. Look for the following row in the comparison:

| Measurement | Before | After | Change |
| --- | ---: | ---: | ---: |
| probes | 15 | 4 | -11 |

To check whether the metric alone triggers a failure, compare against the
same linear baseline again:

```sh
rundelta compare --fail-on-change -- python examples/metrics.py binary
```

Expect runDelta to exit with **1** even though the child exits with **0**.
The comparison reuses the baseline's metrics path. No `--watch` is needed:
the numeric value changed even though stdout stayed identical. A reduction
in probes is still a change, so this check also flags improvements.
