# Assignment 3 dashboard fixture

A committed copy of one workflow run, so a reader can open the result offline
without a runtime.

```
output/field-season-dashboard_il-f1_2023.png    the dashboard
```

- **Field-year:** `il-f1`, 2023, Illinois (Iroquois County), 957 acres.
- **CDL crop:** Corn, 98.1 % of classified field pixels.
- **NDVI:** 7 Sentinel-2 scenes in 2023; 6 fall inside the 1 Apr – 31 Oct window.
- **Weather:** 365 days, zero nulls. 524 mm precipitation, 1,961 GDD.

## What it demonstrates

One command produces four panels on a shared date axis:

1. field-mean Sentinel NDVI at each scene date, with sensor gaps shaded;
2. daily precipitation and the season cumulative;
3. daily max/min temperature with a min–max band and 32 °C / 0 °C references;
4. cumulative GDD from the season start.

The caption strip and the panel annotations are generated from event records, not
typed by hand. The same run also writes a manifest with input hashes and an aligned
daily CSV; both are deliberately not committed because they carry timestamps and
absolute runtime paths.

## Regenerate

From a runtime that holds the three-grower dataset:

```bash
./build.sh /absolute/path/to/my-farm-advisor-runtime
```

The script runs `src/run.py` into a temp directory and copies only the PNG here. Set
`FIELD_ID` / `FIELD_YEAR` to refresh a different field-year; the first argument may be
the runtime root or its `data-pipeline` child.

To write into the canonical runtime output root instead, call `src/run.py` directly
with `--out-dir "$DATA_PIPELINE_DATA_ROOT/data-pipeline/eda/field-season-dashboard"`.
The PNG then lands at `eda/field-season-dashboard/field-season-dashboard_<field>_<year>.png`
relative to `data-pipeline`.

## Why it is committed

`ASSET_POLICY.md` allows generated outputs in Git at exactly one location:
`examples/**/output/`. The PNG is well under the 1 MB per-file cap, so it needs no
Git LFS. `build.sh` fails if a future render crosses that cap rather than silently
adding a large binary.
