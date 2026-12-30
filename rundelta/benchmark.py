"""Collect explicit repeated wall-time measurements without changing run history."""

from datetime import datetime, timezone
from statistics import median


def collect(argv, warmup, runs, execute):
    series = dict(argv=argv, started=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  warmup=warmup, runs=runs, samples=[], status=0, failure=None)
    attempts = 0
    for phase, count in (("warmup", warmup), ("measured", runs)):
        for index in range(1, count + 1):
            attempts += 1
            try:
                run = execute(argv, live=False)
            except (OSError, ValueError, OverflowError) as exc:
                status, kind, error = 2, "launch", str(exc)
            except KeyboardInterrupt:
                status, kind, error = 130, "interrupted", "Interrupted"
            else:
                status = run["status"]
                if status:
                    status = 128 - status if status < 0 else status
                    kind, error = "child", f"exit {status}"
                elif run["errors"]:
                    status, kind, error = 2, "capture", "; ".join(run["errors"])
                else:
                    if phase == "measured":
                        series["samples"].append(run["elapsed"])
                    continue
            series.update(status=status, failure=dict(phase=phase, index=index,
                                                       attempts=attempts, kind=kind, error=error))
            return series
    return series


def statistics(series):
    if series["failure"]:
        raise ValueError("Cannot summarize an incomplete benchmark series")
    samples = series["samples"]
    return median(samples), min(samples), max(samples)


def spread(series):
    _, low, high = statistics(series)
    if len(series["samples"]) == 1:
        return "spread n/a"
    return f"min {low:.3f} s  max {high:.3f} s"
