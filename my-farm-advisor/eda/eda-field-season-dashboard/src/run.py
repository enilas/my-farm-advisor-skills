#!/usr/bin/env python3
"""Build one aligned field-season mini-dashboard from approved data-pipeline inputs.

Examples
--------
    export DATA_PIPELINE_DATA_ROOT=$HOME/my-farm-advisor-runtime
    python src/run.py --field il-f1 --year 2023 --out-dir build

Writes three files into ``--out-dir``: the dashboard PNG, a run manifest with
input hashes and detected events, and the aligned daily table the panels were
drawn from.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from events import DEFAULT_THRESHOLDS, build_captions, detect_events  # noqa: E402
from inputs import DashboardError, input_provenance, load_field_year  # noqa: E402
from metrics import align_ndvi, assess_quality, summarize  # noqa: E402
from render import render_dashboard  # noqa: E402

VERSION = "0.1.0"


def _parse_thresholds(pairs: list[str]) -> dict[str, float]:
    overrides: dict[str, float] = {}
    for pair in pairs:
        if "=" not in pair:
            raise DashboardError(f"--threshold expects key=value, got {pair!r}")
        key, _, raw = pair.partition("=")
        key = key.strip()
        if key not in DEFAULT_THRESHOLDS:
            known = ", ".join(sorted(DEFAULT_THRESHOLDS))
            raise DashboardError(f"Unknown threshold {key!r}. Known: {known}")
        try:
            overrides[key] = float(raw)
        except ValueError as exc:
            raise DashboardError(f"Threshold {key!r} needs a number, got {raw!r}") from exc
    return overrides


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Aligned NDVI + weather + CDL dashboard for one field-year.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--field", required=True, help="field id, e.g. il-f1")
    parser.add_argument("--year", required=True, type=int, help="season year, e.g. 2023")
    parser.add_argument(
        "--data-root",
        default=None,
        help="runtime root or its data-pipeline child; defaults to DATA_PIPELINE_DATA_ROOT",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help="output directory (default: ./field-season-dashboard)",
    )
    parser.add_argument("--season-start", default="04-01", help="MM-DD season start (default 04-01)")
    parser.add_argument("--season-end", default="10-31", help="MM-DD season end (default 10-31)")
    parser.add_argument(
        "--threshold",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="override an event threshold, repeatable",
    )
    parser.add_argument("--dpi", type=int, default=130, help="PNG resolution (default 130)")
    parser.add_argument(
        "--ndvi-full-scale",
        action="store_true",
        help="pin the NDVI axis to 0-1 instead of the data-driven range",
    )
    parser.add_argument("--quiet", action="store_true", help="suppress the summary print")
    return parser


def run(args: argparse.Namespace) -> dict:
    thresholds = _parse_thresholds(args.threshold)

    field_year = load_field_year(
        field_id=args.field,
        year=args.year,
        data_root=args.data_root,
        season_start=args.season_start,
        season_end=args.season_end,
    )

    if not field_year.scenes_in_season:
        raise DashboardError(
            f"{field_year.field_id} has {len(field_year.scenes)} Sentinel scenes in "
            f"{field_year.year} but none inside {args.season_start}..{args.season_end}. "
            "Widen --season-start/--season-end."
        )

    aligned = align_ndvi(field_year.season, field_year)
    metrics = summarize(field_year.season)
    quality = assess_quality(field_year)
    events = detect_events(field_year, metrics, thresholds)
    captions = build_captions(field_year, metrics, events, thresholds)

    out_dir = Path(args.out_dir).expanduser() if args.out_dir else Path.cwd() / "field-season-dashboard"
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"field-season-dashboard_{field_year.field_id}_{field_year.year}"
    png_path = out_dir / f"{stem}.png"
    manifest_path = out_dir / f"{stem}.json"
    table_path = out_dir / f"{stem}_aligned_daily.csv"

    render_dashboard(
        field_year=field_year,
        metrics=metrics,
        events=events,
        captions=captions,
        out_png=png_path,
        ndvi_full_scale=args.ndvi_full_scale,
        dpi=args.dpi,
    )

    aligned.to_csv(table_path, index=False, float_format="%.4f")

    manifest = {
        "schema_version": 1,
        "tool": {"name": "eda-field-season-dashboard", "version": VERSION},
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "field_year": {
            "field_id": field_year.field_id,
            "year": field_year.year,
            "grower": field_year.grower,
            "farm": field_year.farm,
            "county": field_year.county,
            "area_acres": field_year.area_acres,
            "cdl_crop": field_year.cdl_crop,
            "cdl_purity_pct": round(field_year.cdl_purity, 2),
            "cdl_classes": list(field_year.cdl_classes),
        },
        "season_window": {
            "start": field_year.season["date"].min().date().isoformat(),
            "end": field_year.season["date"].max().date().isoformat(),
            "days": int(len(field_year.season)),
        },
        "thresholds": {**DEFAULT_THRESHOLDS, **thresholds},
        "scenes": [
            {
                "date": scene.scene_date.date().isoformat(),
                "mean_ndvi": round(scene.mean_ndvi, 4),
                "cloud_cover_pct": scene.cloud_cover,
                "valid_pixels": scene.valid_pixels,
            }
            for scene in field_year.scenes
        ],
        "scenes_in_season": [scene.scene_date.date().isoformat() for scene in field_year.scenes_in_season],
        "metrics": metrics.as_dict(),
        "data_quality": quality.as_dict(),
        "events": [event.as_dict() for event in events],
        "captions": captions,
        "inputs": input_provenance(field_year),
        "outputs": {
            "dashboard_png": str(png_path),
            "aligned_daily_csv": str(table_path),
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    if not args.quiet:
        scene_count = len(field_year.scenes_in_season)
        print(f"dashboard  {png_path}")
        print(f"manifest   {manifest_path}")
        print(f"daily      {table_path}")
        print(
            f"{field_year.field_id} {field_year.year} {field_year.cdl_crop} "
            f"({field_year.cdl_purity:.1f}% CDL) \u00b7 {scene_count} scene"
            f"{'' if scene_count == 1 else 's'} "
            f"\u00b7 {metrics.precip_total_mm:.0f} mm \u00b7 {metrics.gdd_total:.0f} GDD"
        )

    for warning in quality.warnings:
        print(f"warning: sparse NDVI coverage \u2014 {warning}", file=sys.stderr)

    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        run(args)
    except DashboardError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
