# Compare saved runs without rerunning a command

`rundelta history` lists the saved run IDs. `rundelta diff BEFORE AFTER` compares two saved snapshots directly; it does not execute either command or create another run. The first ID is **Before** and the second is **After**.

## Record the same JSON file three times

Run these commands from a fresh temporary project directory with runDelta installed. Each command writes `sample.json` at the same path, then records that file. The first two files contain the same JSON data but use a different key order. The third changes the score.

```sh
rundelta record --name json-preview --watch sample.json --quiet -- python3 -c 'from pathlib import Path; Path("sample.json").write_text("{\"name\": \"Ada\", \"score\": 7}\n", encoding="utf-8")'
rundelta record --name json-preview --watch sample.json --quiet -- python3 -c 'from pathlib import Path; Path("sample.json").write_text("{\"score\": 7, \"name\": \"Ada\"}\n", encoding="utf-8")'
rundelta record --name json-preview --watch sample.json --quiet -- python3 -c 'from pathlib import Path; Path("sample.json").write_text("{\"score\": 8, \"name\": \"Ada\"}\n", encoding="utf-8")'
rundelta history --limit 3
```

In a fresh history database, the runs are `1`, `2` and `3`. If your IDs differ, use the IDs printed by `history` instead.

## Compare formatting-only and value changes

```sh
rundelta diff 1 2
rundelta diff 2 3
```

The first comparison reports `./sample.json` as changed, but its detail ends with `no difference in normalized preview`. JSON previews are parsed and rendered with sorted keys, so the key-order-only edit does not create a noisy line diff. The second comparison shows the actual `score` change from `7` to `8`.

This readable preview does **not** redefine whether a file changed. runDelta hashes the complete file bytes, so whitespace and key-order changes still produce a different digest. The preview is only a human-friendly explanation of that byte-level change.

To make either difference fail an automated check, add `--fail-on-change`:

```sh
rundelta diff 1 2 --fail-on-change
rundelta diff 2 3 --fail-on-change
```

Both commands print `Check failed: results changed.` to standard error and exit with status `1`. The first one fails even though the normalized JSON previews are identical: the saved file bytes differ. The second fails because the JSON value itself changed.

`diff` is read-only. Repeating either command does not rerun the original program or add a history entry. Use `rundelta history` afterward to confirm that the same saved runs remain available.
