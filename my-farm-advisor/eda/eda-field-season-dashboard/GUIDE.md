---
name: eda-field-season-dashboard
description: >
  Workflow contract for the field-season dashboard: inputs, alignment, metric
  definitions, event thresholds, and the four-panel figure.
version: "0.1.0"
author: Boreal Bytes
tags: [eda, ndvi, weather, gdd, cdl, contract]
---

# Workflow: field-season dashboard

## Question

For this field-year, what did the season look like — when did the canopy grow, when
did water and heat arrive, and which events explain the shape of the NDVI curve?

## Stages

The workflow is four stages. Each stage fails loudly rather than guessing, and the
manifest records what was read.

### 1. Load the approved inputs

Resolved from `DATA_PIPELINE_DATA_ROOT` (either the runtime root or its
`data-pipeline` child):

| Input | Path under the field | Use |
|---|---|---|
| Field boundary | `boundary/field_boundary.geojson` | acres, county, NDVI mask |
| CDL crop-year | `<farm>/derived/tables/*_<year>_cdl.csv` | crop name and purity |
| Daily weather | `weather/daily_weather.csv` | precipitation, temperature, GDD |
| Sentinel NDVI | `satellite/sentinel/<year>/sentinel_YYYYMMDD/sentinel_YYYYMMDD_ndvi.tif` | NDVI panel |

Validation rules:

- The field id must resolve to exactly one directory under `growers/*/farms/*/fields/`.
- A CDL table for the year must contain a row for the field; the top `pct` class wins.
- The season window must have a continuous daily weather series. Any missing day is an
  error, not a gap to interpolate.
- At least one Sentinel scene must fall inside the season window.

### 2. Confirm the crop-year

The CDL table is the only crop source. The manifest carries the full class list, so a
98 % corn field is visibly different from a 60 % corn field before anyone reads a
caption.

### 3. Align on a daily axis

One frame keyed by `date` carries weather, GDD, cumulative precipitation, and a
nullable `ndvi` column joined by scene date. All four panels are drawn from this frame
or from columns derived from it, so a date cannot mean two different things in two
panels.

Scenes outside the window are excluded from the panels and counted in the panel
subtitle and footer; a pre-season bare-soil scene must not anchor the left edge.

### 4. Derive seasonal metrics

- **GDD**: `max(0, min((T2M_MAX + T2M_MIN) / 2, 30) - 10)`, accumulated from the season
  start. Base 10 °C and cap 30 °C match the repository's NASA POWER convention.
- **Precipitation**: daily `PRECTOTCORR` (mm/day) and its running sum.
- **Temperature**: daily max/min plus a min–max band; reference lines at 32 °C for heat
  stress and 0 °C for frost.
- **NDVI**: field-mean of the SCL-masked scene, one value per scene date.

## Event Detection

Weather uses absolute thresholds; NDVI uses relative change, because a dip means the
same thing whether the field peaks at 0.45 or 0.85.

| Event | Default rule |
|---|---|
| Heavy rain | `PRECTOTCORR ≥ 25 mm` in a day (very heavy ≥ 40 mm) |
| Dry spell | longest run `≥ 14` consecutive days under `1 mm/day` |
| Hot day | `T2M_MAX ≥ 32 °C` (extreme ≥ 35 °C) |
| Cool period | longest run `≥ 5` consecutive days with mean `T2M < 15 °C` |
| Frost | any `T2M_MIN < 0 °C` inside the window |
| NDVI rise | `≥ 0.10` increase between consecutive scenes |
| NDVI dip | `≥ 0.08` drop **and** `≥ 10 %` relative decline |
| NDVI peak | highest field-mean scene |

Override any threshold with `--threshold key=value`; the manifest stores the effective
set so a reader can tell a default from a local choice.

## Figure Contract

- Four stacked panels, one shared x axis, month ticks only where the season has data.
  Each panel is numbered and named with its metric (`01 · NDVI`, `02 · Precipitation`,
  `03 · Temperature and extremes`, `04 · Cumulative GDD`) before any descriptive phrase,
  so the required four are identifiable without reading the y axis.
- Thin vertical rules at every in-season NDVI scene date cross all four panels; that is
  how alignment is demonstrated, not asserted.
- NDVI gaps longer than 25 days are shaded and labeled "no Sentinel scene".
- The NDVI y axis starts at 0 and autoscales upward; `--ndvi-full-scale` pins it to 0–1.
- Every axis carries units. Legends name the encoding, not the column.
- Captions sit in a strip under the panels, at most six, each one sentence with the
  numbers that produced it and a parenthetical naming the panel(s) it summarizes
  (`(NDVI panel)`, `(precipitation panel)`, …).
- The footer names the season window, the scene count inside and outside it, and all
  four input sources.

## Outputs

| File | Purpose |
|---|---|
| `field-season-dashboard_<field>_<year>.png` | the dashboard |
| `field-season-dashboard_<field>_<year>.json` | inputs with sha256, metrics, events, captions |
| `field-season-dashboard_<field>_<year>_aligned_daily.csv` | the daily frame any panel can be checked against |

The manifest also carries a `data_quality` block: in-season scene count, largest
scene gap, the lowest per-scene valid-pixel share, and a `sparse` flag with its
reasons. Sparsity warns on stderr and records in the manifest; it never fails a run,
because a genuinely thin year is still a real answer.

Default destination is a working directory. The committed example writes its PNG to
`examples/assignment-3-dashboard/output/`, the only location `ASSET_POLICY.md`
permits tracked generated output.

## Limits

- **Sentinel-only is a choice, not an accident.** The pipeline also stores Landsat
  NDVI. On `il-f1` 2023 the two sensors differ by roughly 0.3 NDVI at peak, so a merged
  series would show a sensor change as a crop change. If a future run needs denser
  sampling, add a sensor column and plot the sensors separately — do not concatenate.
- **Seven scenes is a sparse curve.** The shaded gaps are the honest read; they are not
  a crop failure and must not be described as one. `data_quality` records the count,
  the largest gap, and each scene's valid-pixel share in the manifest.
- **One calendar year per run.** The season window must start and end in the same
  year, so a Southern-Hemisphere season that crosses New Year needs a two-year window
  and is not supported yet.
- **No planting date exists in the data.** GDD starts at the season window, which is a
  convention, not an observation. Frost runs are recorded in the manifest (last spring
  frost, first fall frost) but are not captioned: without a planting date, "frost after
  emergence" cannot be claimed from these files.
- **Weather is a single NASA POWER cell.** It is not a field measurement and cannot
  resolve within-field variation.
- **CDL is annual and classified.** Purity below ~90 % means the field is not a clean
  single-crop year; report the class list rather than rounding to one crop.

## Extending

- Crop-dependent wording belongs in `events.py` next to the detectors, so the sentence
  and the record stay adjacent.
- A new panel needs a column on the aligned frame first; if the column is not there,
  the panel is not ready.
- Keep `src/inputs.py` the only place that resolves runtime paths. A second resolver
  is how two panels end up reading two different years.
- Changing `src/render.py` re-triggers figure review for every committed example that
  it draws.
