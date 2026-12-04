"""Resolve and validate the approved data-pipeline inputs for one field-year.

Every value the dashboard draws comes from here. Nothing is invented: a missing
CDL row, a short weather series, or an empty Sentinel manifest raises
``DashboardError`` with the path that failed, so a bad run never renders a
plausible-looking but empty panel.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.mask import mask

WEATHER_REQUIRED = ("T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR")


class DashboardError(RuntimeError):
    """Raised when an approved input is missing, ambiguous, or unusable."""


@dataclass(frozen=True)
class Scene:
    """One Sentinel NDVI scene reduced to the field mean."""

    scene_date: pd.Timestamp
    path: Path
    cloud_cover: float | None
    mean_ndvi: float
    valid_pixels: int


@dataclass(frozen=True)
class FieldYear:
    """Everything the dashboard needs for one field and one season."""

    field_id: str
    year: int
    grower: str
    farm: str
    field_dir: Path
    cdl_crop: str
    cdl_purity: float
    cdl_table: Path
    cdl_classes: tuple[dict[str, Any], ...]
    weather_csv: Path
    weather: pd.DataFrame
    season: pd.DataFrame
    boundary_path: Path
    boundary: gpd.GeoDataFrame
    area_acres: float | None
    county: str | None
    scenes: tuple[Scene, ...]
    sentinel_manifest: Path

    @property
    def scenes_in_season(self) -> tuple[Scene, ...]:
        start = self.season["date"].min()
        end = self.season["date"].max()
        return tuple(s for s in self.scenes if start <= s.scene_date <= end)


def resolve_data_root(raw: str | None = None) -> Path:
    """Return the directory that directly contains ``growers/``.

    Accepts either the runtime root (``.../my-farm-advisor-runtime``) or its
    ``data-pipeline`` child, because both are used in the docs.
    """

    candidate = raw or os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not candidate:
        raise DashboardError(
            "DATA_PIPELINE_DATA_ROOT is not set. Export it (for example "
            "`export DATA_PIPELINE_DATA_ROOT=$HOME/my-farm-advisor-runtime`) "
            "or pass --data-root."
        )

    root = Path(candidate).expanduser()
    if not root.is_absolute():
        raise DashboardError(f"DATA_PIPELINE_DATA_ROOT must be absolute, got: {candidate}")
    root = root.resolve(strict=False)

    for option in (root / "data-pipeline", root):
        if (option / "growers").is_dir():
            return option

    raise DashboardError(
        f"No growers/ directory under {root} or {root / 'data-pipeline'}. "
        "Run data-pipeline/scripts/install.sh first."
    )


def _locate_field(data_root: Path, field_id: str) -> tuple[Path, str, str]:
    matches = sorted(data_root.glob(f"growers/*/farms/*/fields/{field_id}"))
    if not matches:
        raise DashboardError(
            f"Field {field_id!r} not found under {data_root / 'growers'}. "
            "Check the field id or refresh the runtime data."
        )
    if len(matches) > 1:
        listed = ", ".join(str(m) for m in matches)
        raise DashboardError(f"Field {field_id!r} is ambiguous: {listed}")
    field_dir = matches[0]
    grower = field_dir.parents[3].name
    farm = field_dir.parents[1].name
    return field_dir, grower, farm


def _load_cdl(
    field_dir: Path, field_id: str, year: int
) -> tuple[Path, str, float, tuple[dict[str, Any], ...]]:
    farm_dir = field_dir.parents[1]
    tables = sorted((farm_dir / "derived" / "tables").glob(f"*_{year}_cdl.csv"))
    if not tables:
        raise DashboardError(
            f"No CDL table for {year} under {farm_dir / 'derived' / 'tables'} "
            f"(expected *_{year}_cdl.csv)."
        )

    for table in tables:
        frame = pd.read_csv(table)
        if "field_id" not in frame.columns or "pct" not in frame.columns:
            raise DashboardError(f"CDL table {table} is missing field_id/pct columns.")
        subset = frame[frame["field_id"] == field_id]
        if subset.empty:
            continue
        subset = subset.sort_values("pct", ascending=False).reset_index(drop=True)
        top = subset.iloc[0]
        classes = tuple(
            {
                "crop_code": int(row["crop_code"]) if "crop_code" in row else None,
                "crop_name": str(row["crop_name"]),
                "pixel_count": int(row["pixel_count"]) if "pixel_count" in row else None,
                "pct": float(row["pct"]),
            }
            for _, row in subset.iterrows()
        )
        return table, str(top["crop_name"]), float(top["pct"]), classes

    raise DashboardError(
        f"CDL table(s) for {year} exist but none contain field_id={field_id!r}: "
        + ", ".join(str(t) for t in tables)
    )


def _season_bounds(year: int, start_md: str, end_md: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    try:
        start = pd.Timestamp(f"{year}-{start_md}")
        end = pd.Timestamp(f"{year}-{end_md}")
    except ValueError as exc:  # pragma: no cover - argparse validates the shape
        raise DashboardError(f"Invalid season window: {start_md} to {end_md}") from exc
    if start >= end:
        raise DashboardError(f"Season start {start.date()} must precede end {end.date()}.")
    return start, end


def _load_weather(
    path: Path, year: int, start: pd.Timestamp, end: pd.Timestamp
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if not path.is_file():
        raise DashboardError(f"Weather file not found: {path}")
    frame = pd.read_csv(path)
    if "date" not in frame.columns:
        raise DashboardError(f"Weather file {path} has no date column.")
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    if frame["date"].isna().any():
        raise DashboardError(f"Weather file {path} contains unparseable dates.")

    missing = [column for column in WEATHER_REQUIRED if column not in frame.columns]
    if missing:
        raise DashboardError(
            f"Weather file {path} is missing required columns: {', '.join(missing)}"
        )

    frame = frame[frame["date"].dt.year == year].sort_values("date").reset_index(drop=True)
    if frame.empty:
        raise DashboardError(f"Weather file {path} has no rows for {year}.")

    expected = pd.date_range(start, end, freq="D")
    season = frame[(frame["date"] >= start) & (frame["date"] <= end)]
    season = season.set_index("date").reindex(expected).rename_axis("date").reset_index()
    nulls = season[list(WEATHER_REQUIRED)].isna()
    if bool(nulls.to_numpy().any()):
        counts = ", ".join(
            f"{column}={int(count)}" for column, count in nulls.sum().items() if count
        )
        first_bad = season.loc[nulls.any(axis=1), "date"].iloc[0]
        raise DashboardError(
            f"Weather file {path} has missing values between {start.date()} and "
            f"{end.date()} ({counts}); first bad day {first_bad.date()}. "
            "The season window needs a complete, continuous series."
        )

    return frame, season


def _scene_mean_ndvi(path: Path, boundary: gpd.GeoDataFrame) -> tuple[float, int]:
    with rasterio.open(path) as src:
        projected = boundary.to_crs(src.crs)
        geometries = [geom for geom in projected.geometry if geom is not None]
        if not geometries:
            raise DashboardError(f"Field boundary has no usable geometry for {path}.")
        array, _ = mask(src, geometries, crop=True, filled=False)
        values = array[0].filled(np.nan).astype("float32")
        valid = values[np.isfinite(values)]
        if valid.size == 0:
            raise DashboardError(f"NDVI raster {path} has no valid pixels inside the field.")
        return float(valid.mean()), int(valid.size)


def _load_scenes(
    data_root: Path, field_dir: Path, year: int, boundary: gpd.GeoDataFrame
) -> tuple[tuple[Scene, ...], Path]:
    manifest_path = field_dir / "satellite" / "sentinel" / "manifest.json"
    if not manifest_path.is_file():
        raise DashboardError(
            f"Sentinel manifest not found: {manifest_path}. "
            "Run the data-pipeline satellite ingest for this field first."
        )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = [entry for entry in manifest.get("years", []) if int(entry.get("year", 0)) == year]
    if not entries:
        raise DashboardError(
            f"Sentinel manifest {manifest_path} has no entry for {year}. "
            f"Available years: {sorted(int(e['year']) for e in manifest.get('years', []))}"
        )

    scenes: list[Scene] = []
    for record in entries[0].get("scenes", []):
        relative = record.get("ndvi_tif")
        if not relative:
            continue
        path = (data_root / relative).resolve(strict=False)
        if not path.is_file():
            raise DashboardError(f"Sentinel NDVI raster listed in manifest is missing: {path}")
        mean, pixels = _scene_mean_ndvi(path, boundary)
        cloud = record.get("cloud_cover")
        scenes.append(
            Scene(
                scene_date=pd.Timestamp(record["scene_date"]),
                path=path,
                cloud_cover=None if cloud is None else float(cloud),
                mean_ndvi=mean,
                valid_pixels=pixels,
            )
        )

    if not scenes:
        raise DashboardError(
            f"Sentinel manifest {manifest_path} lists no usable NDVI scenes for {year}."
        )

    scenes.sort(key=lambda scene: scene.scene_date)
    return tuple(scenes), manifest_path


def load_field_year(
    field_id: str,
    year: int,
    data_root: str | Path | None = None,
    season_start: str = "04-01",
    season_end: str = "10-31",
) -> FieldYear:
    """Load and validate one field-year from the approved data-pipeline inputs."""

    resolved_root = (
        Path(data_root).expanduser().resolve(strict=False)
        if data_root is not None
        else resolve_data_root()
    )
    if not (resolved_root / "growers").is_dir():
        resolved_root = resolve_data_root(str(resolved_root))

    field_dir, grower, farm = _locate_field(resolved_root, field_id)
    boundary_path = field_dir / "boundary" / "field_boundary.geojson"
    if not boundary_path.is_file():
        raise DashboardError(f"Field boundary not found: {boundary_path}")

    boundary = gpd.read_file(boundary_path)
    if boundary.empty:
        raise DashboardError(f"Field boundary is empty: {boundary_path}")

    properties = boundary.iloc[0]
    area_acres = properties.get("area_acres")
    if area_acres is not None and not pd.isna(area_acres):
        area_acres = float(area_acres)
    else:
        area_acres = None
    county = properties.get("county")

    cdl_table, cdl_crop, cdl_purity, cdl_classes = _load_cdl(field_dir, field_id, year)

    start, end = _season_bounds(year, season_start, season_end)
    weather_csv = field_dir / "weather" / "daily_weather.csv"
    weather, season = _load_weather(weather_csv, year, start, end)

    scenes, manifest_path = _load_scenes(resolved_root, field_dir, year, boundary)

    return FieldYear(
        field_id=field_id,
        year=year,
        grower=grower,
        farm=farm,
        field_dir=field_dir,
        cdl_crop=cdl_crop,
        cdl_purity=cdl_purity,
        cdl_table=cdl_table,
        cdl_classes=cdl_classes,
        weather_csv=weather_csv,
        weather=weather,
        season=season,
        boundary_path=boundary_path,
        boundary=boundary,
        area_acres=area_acres,
        county=None if county is None or pd.isna(county) else str(county),
        scenes=scenes,
        sentinel_manifest=manifest_path,
    )


def sha256_prefix(path: Path, length: int = 16) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()[:length]


def input_provenance(field_year: FieldYear) -> dict[str, Any]:
    """A small, source-named record of every file the run read."""

    files = {
        "field_boundary": field_year.boundary_path,
        "daily_weather": field_year.weather_csv,
        "cdl_table": field_year.cdl_table,
        "sentinel_manifest": field_year.sentinel_manifest,
    }
    for scene in field_year.scenes:
        files[f"sentinel_ndvi_{scene.scene_date:%Y%m%d}"] = scene.path

    return {
        "field_dir": str(field_year.field_dir),
        "files": {
            name: {"path": str(path), "sha256": sha256_prefix(path)}
            for name, path in files.items()
        },
    }
