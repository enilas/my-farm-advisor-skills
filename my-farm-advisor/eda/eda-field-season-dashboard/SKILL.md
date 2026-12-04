---
name: eda-field-season-dashboard
description: >
  Render one aligned field-season mini-dashboard for a single field-year: Sentinel-2
  NDVI, daily precipitation, temperature extremes, and cumulative GDD on a shared date
  axis, with CDL crop-year selection and generated event callouts.
version: "0.1.0"
author: Boreal Bytes
license: Apache-2.0
tags: [eda, ndvi, weather, gdd, cdl, sentinel, dashboard, seasonal]
---

# Field-Season Dashboard

Use this workflow when a request is about **one field and one growing season**: what
the weather did, how the canopy responded, and which events explain the shape of the
year. It is the runnable answer to "show me this field-year", not a portfolio report.

## Start Here

- Read [README.md](README.md) for the result, the quick-start command, and what the
  four panels mean.
- Read [GUIDE.md](GUIDE.md) for the stage contract, metric definitions, event
  thresholds, and the figure rules.
- Read [PROVENANCE.md](PROVENANCE.md) before changing which inputs are allowed.
- Run [`src/run.py`](src/run.py) directly, or use the committed example
  [`examples/assignment-3-dashboard/build.sh`](examples/assignment-3-dashboard/build.sh).
- See the rendered result:
  [`examples/assignment-3-dashboard/output/field-season-dashboard_il-f1_2023.png`](examples/assignment-3-dashboard/output/field-season-dashboard_il-f1_2023.png).

## What It Produces

One PNG with four panels on a shared date axis, plus a run manifest and the aligned
daily table:

1. **Vegetation vigour** — Sentinel-2 field-mean NDVI at each scene date, with sensor
   gaps shaded and labeled.
2. **Water supply** — daily precipitation bars and the season cumulative.
3. **Temperature and extremes** — daily max/min with a min–max band and reference
   lines at 32 °C and 0 °C.
4. **Heat accumulation** — cumulative GDD, base 10 °C with a 30 °C cap.

Below the panels, a caption strip states the few events that explain the season, each
built from a detector that also wrote a structured record into the manifest.

## Non-Negotiables

- **NDVI is Sentinel-2 per-scene, never the mixed-sensor annual composite.** The
  prebuilt `ndvi_year_<year>_composite.tif` and the 15-scene summary count merge
  Sentinel with Landsat; the two sensors disagree by ~0.3 NDVI on the same field, so
  mixing them would draw a fake jump. Use the `satellite/sentinel/<year>/*/*_ndvi.tif`
  scenes.
- **The crop comes from a CDL table**, never from `field.json` or a rotation guess.
  The selected field-year must have a row in `derived/tables/*_<year>_cdl.csv`.
- **The season window is explicit.** `data-pipeline` has no planting date; the default
  window is 1 Apr – 31 Oct and is printed on the figure. Never call it a planting date.
- **No event, no sentence.** Captions render only from detected events with dates and
  numbers behind them.

## Scope

- One field-year per run. `--year` is a parameter, so the all-years image is a loop,
  not new code.
- Inputs come only from `data-pipeline` and its children (`growers/`, `derived/`).
- Generated PNGs are committed only under `examples/**/output/` per `ASSET_POLICY.md`.
