# Compare saved runs without rerunning a command

If you already have runs to compare, open the directory where you recorded them
and skip to [Find the run IDs](#find-the-run-ids).

## Record two sample runs

In a new, empty directory, run:

```sh
rundelta record -- python -c "print('alpha')"
rundelta record -- python -c "print('beta')"
```

## Find the run IDs

```sh
rundelta history
```

History lists the newest run first. Read the `ID` column next to each command.
In this example, `beta` is ID 2 and `alpha` is ID 1. Substitute your own IDs below
if you're using existing runs.

## Compare in both directions

```sh
rundelta diff 1 2
```

The first ID sets **Before** and the second sets **After**. Look for these lines
in the stdout diff:

```diff
-alpha
+beta
```

Swap the IDs to see the change from the other direction:

```sh
rundelta diff 2 1
```

Now the diff shows `-beta` and `+alpha`. The argument order determines the direction,
regardless of which run is newer or marked as the baseline.

```sh
rundelta history
```

The same two IDs remain, with ID 2 still marked as the default baseline.
Both comparisons read saved snapshots without running either command again.
