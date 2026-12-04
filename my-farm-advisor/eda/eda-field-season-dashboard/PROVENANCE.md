# Field-Season Dashboard Provenance

This package is original code written for the My Farm Advisor skill catalog. It does
not import, vendor, or partially copy any external skill. It reads runtime data that
the `data-pipeline` skill produced; the providers behind that data are listed below.

## Code

- `src/inputs.py`, `src/metrics.py`, `src/events.py`, `src/render.py`, `src/run.py`:
  original, Apache-2.0, first commit on branch `assignment-3`.
- No code is copied from `superior-byte-works-skills` or from the excluded legacy
  packages (`superior-byte-works-wrighter`,
  `superior-byte-works-google-timesfm-forecasting`).
- The GDD definition (base 10 °C, cap 30 °C on the daily mean) follows the repository's
  existing NASA POWER guide and the `eda-field-portfolio` conventions so the whole
  catalog agrees on one number.

## Approved input area

Only `data-pipeline` and its children are read, under `DATA_PIPELINE_DATA_ROOT`:

| Input | Producer | Provider |
|---|---|---|
| Field boundary | `data-pipeline` ingest | USDA CSB (US) |
| CDL crop-year tables | `data-pipeline` ingest | USDA NASS Cropland Data Layer |
| `daily_weather.csv` | `data-pipeline` ingest | NASA POWER (S3 Zarr, field centroid) |
| Sentinel-2 NDVI rasters | `data-pipeline` ingest | Copernicus Sentinel-2 L2A via Microsoft Planetary Computer STAC |
| Sentinel manifest | `data-pipeline` ingest | the same scene records, including cloud cover and coverage |

## Deliberate exclusions

- **Landsat NDVI** is present in the runtime but not used. Mixing it with Sentinel in
  one line would encode a sensor offset as a vegetation change. See
  [GUIDE.md](GUIDE.md#limits).
- **`derived/features/ndvi_year_<year>_composite.tif`** is a static annual composite of
  Sentinel and Landsat. It is not a time series and is not used for the NDVI panel.
- **`derived/summaries/ndvi_yearly_summary.json`** reports `scene_count` for that merged
  composite (15 for `il-f1` 2023). The dashboard reports the Sentinel count (7) from the
  Sentinel manifest instead, and never presents 15 as Sentinel coverage.
- **`field.json` `crop`** is not a crop-year source. The CDL table is.

## Assets

The committed dashboard PNG lives at
`examples/assignment-3-dashboard/output/` because `ASSET_POLICY.md` permits tracked
generated output at exactly that location. It is well under the 1 MB per-file cap, so
no Git LFS is involved. Manifests, aligned tables, and any other run output stay out of
Git: they carry timestamps and absolute runtime paths.
