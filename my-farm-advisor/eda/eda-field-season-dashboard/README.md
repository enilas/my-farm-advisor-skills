# Field-Season Dashboard

One field, one growing season, four aligned panels. This skill turns the approved
`data-pipeline` inputs into a single PNG an advisor can read in ten seconds, plus the
manifest and daily table that let a reviewer check every number on it.

![Field-season dashboard for il-f1, 2023, corn](examples/assignment-3-dashboard/output/field-season-dashboard_il-f1_2023.png)

## The worked example

| Item | Value |
|---|---|
| Field | `il-f1` — Illinois, Iroquois County, 957 acres |
| Year | 2023 |
| CDL crop | **Corn**, 98.1 % of classified field pixels |
| Sentinel NDVI | 7 scenes in 2023; 6 inside the 1 Apr – 31 Oct window |
| Weather | `daily_weather.csv`, 365 days, zero nulls in 2023 |
| Season totals | 524 mm precipitation · 1,961 GDD (base 10 °C, cap 30 °C) |

The NDVI curve rises from 0.13 on 10 May to a 0.56 peak on 19 Jul, holds near 0.52
through early September, then falls to 0.17 by 2 October. The captions on the figure
are generated from those detections, not written by hand:

> • NDVI peaks at 0.56 on 19 Jul, 913 GDD into a 1961 GDD season (NDVI and GDD panels).
> • Rapid green-up between 09 Jun and 19 Jul: NDVI 0.27 to 0.56, +0.29 (NDVI panel).
> • Season-end decline between 02 Sep and 02 Oct: NDVI 0.52 to 0.17, -67% (NDVI panel).
> • Wettest day 05 Aug: 51 mm; 524 mm fell across 214 days, 76 of them wet (precipitation panel).
> • Hottest day 27 Jul at 36.6 °C, with 26 days at or above 32 °C (temperature panel).
> • Coolest stretch 21 Apr to 04 May: 14 days averaging 8.6 °C (temperature panel).

## Quick start

```bash
export DATA_PIPELINE_DATA_ROOT=$HOME/my-farm-advisor-runtime

# from the skill root
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" src/run.py \
  --field il-f1 --year 2023 --out-dir build
```

Or refresh the committed example in one step:

```bash
examples/assignment-3-dashboard/build.sh "$DATA_PIPELINE_DATA_ROOT"
```

Outputs:

| File | Purpose |
|---|---|
| `field-season-dashboard_<field>_<year>.png` | the dashboard |
| `field-season-dashboard_<field>_<year>.json` | input hashes, metrics, events, captions |
| `field-season-dashboard_<field>_<year>_aligned_daily.csv` | the daily frame behind every panel |

## The four panels

The figure numbers and names each panel so the required metric is explicit.

1. **01 · NDVI — vegetation vigour** — field-mean Sentinel-2 NDVI at each scene date.
   Shaded bands are stretches longer than 25 days with no scene; the panel subtitle and
   footer give the counts, so a gap is never mistaken for a collapse.
2. **02 · Precipitation — water supply** — daily precipitation bars against the season
   cumulative. The heaviest days are annotated; a dry spell, when detected, is shaded.
3. **03 · Temperature and extremes** — daily max and min with a min–max band, reference
   lines at 32 °C and 0 °C, and the hottest day called out.
4. **04 · Cumulative GDD — heat accumulation** — cumulative GDD from the season start,
   with markers at NDVI scene dates and the date the season crossed 50 % of its GDD.

A thin vertical rule at each scene date crosses all four panels. That is the alignment:
every panel is reading the same dates, not just the same columns.

## Weather metrics

Computed from `daily_weather.csv` for the season window; the same numbers appear in
the manifest and on the figure.

- **Precipitation** — daily `PRECTOTCORR` (mm/day), the running sum, wet days
  (`≥ 1 mm`), and the wettest day. On `il-f1` 2023: 524 mm over 214 days, 76 wet days,
  wettest 51 mm on 5 Aug.
- **Temperature** — daily `T2M_MAX` / `T2M_MIN` with a min–max band and reference
  lines at 32 °C (heat) and 0 °C (frost). On `il-f1` 2023: mean 18.7 °C, min −4.7 °C,
  max 36.6 °C, 26 days `≥ 32 °C`, 2 `≥ 35 °C`.
- **Cumulative GDD** — `max(0, min((T2M_MAX + T2M_MIN) / 2, 30 °C) − 10 °C)` per day,
  summed from the season start: 1,961 °C·d, 50 % crossed on 24 Jul.
- **Event detectors** — heavy rain `≥ 25 mm` (very heavy `≥ 40 mm`), dry spell `≥ 14`
  days under `1 mm/day`, hot day `≥ 32 °C`, cool period `≥ 5` days with mean `< 15 °C`,
  frost `T2M_MIN < 0 °C`, NDVI rise `≥ 0.10`, NDVI dip `≥ 0.08` and `≥ 10 %`.
  Thresholds are overridable with `--threshold key=value`.

## Why Sentinel-only

The pipeline also stores a 15-scene annual NDVI composite for this field. It is **not**
used here: that product merges 7 Sentinel scenes with 8 Landsat scenes, and on `il-f1`
the two sensors disagree by roughly 0.3 NDVI at peak (0.56 vs 0.87). Concatenating
them would draw a sensor change as a crop change. The dashboard uses the per-scene
Sentinel rasters, and reports the 7-scene reality instead of hiding it.

## Known limitations

- **Sentinel-only by design.** See [Why Sentinel-only](#why-sentinel-only); do not add
  Landsat to the same line, add a sensor column and plot them separately.
- **No planting date exists in the data.** GDD starts at the 1 Apr – 31 Oct window,
  printed on the figure. Frost runs are recorded in the manifest but never captioned,
  because "frost after emergence" cannot be claimed without a planting date.
- **Sparse sampling.** Six in-season scenes leave gaps up to 40 days; the shaded bands
  are the honest read, not a crop failure. `data_quality` records the scene count, the
  largest gap, and each scene's valid-pixel share, and warns on stderr.
- **Weather is one NASA POWER cell** at the field centroid — not a field measurement,
  so it cannot resolve within-field variation.
- **CDL is annual and classified.** Purity below ~90 % means the year is not a clean
  single-crop year; report the class list instead of rounding to one crop.
- **One calendar year per run.** A season that crosses New Year (Southern Hemisphere)
  is not supported yet.

## Inputs

Only `data-pipeline` and its children are read:

```text
growers/il-grower/farms/il-grower-illinois/
├── derived/tables/il_grower_illinois_2023_cdl.csv      crop-year selection
└── fields/il-f1/
    ├── boundary/field_boundary.geojson                  acres, county, NDVI mask
    ├── weather/daily_weather.csv                        precipitation, temperature
    └── satellite/sentinel/2023/sentinel_*/sentinel_*_ndvi.tif
```

## Options

| Flag | Default | Effect |
|---|---|---|
| `--field`, `--year` | required | which field-year |
| `--data-root` | `$DATA_PIPELINE_DATA_ROOT` | runtime root or its `data-pipeline` child |
| `--season-start`, `--season-end` | `04-01`, `10-31` | season window (MM-DD) |
| `--threshold KEY=VALUE` | see [GUIDE.md](GUIDE.md) | override one event threshold |
| `--ndvi-full-scale` | off | pin the NDVI axis to 0–1 |
| `--dpi` | 130 | PNG resolution |

## Read next

- [GUIDE.md](GUIDE.md) — stage contract, metric definitions, thresholds, figure rules.
- [PROVENANCE.md](PROVENANCE.md) — what is original code and which inputs are allowed.
- [INDEX.md](INDEX.md) — file map.
- [examples/assignment-3-dashboard/README.md](examples/assignment-3-dashboard/README.md) — the committed run.
