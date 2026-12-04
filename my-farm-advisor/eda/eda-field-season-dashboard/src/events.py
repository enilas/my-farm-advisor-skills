"""Event detection and caption text for one field-season.

Weather events use absolute, agronomically meaningful thresholds. NDVI events
use relative change, because a dipping Sentinel scene means the same thing
whether the field peaks at 0.45 or 0.85. Every caption is rendered from the
structured records below, so no sentence can appear without a detector behind
it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

import numpy as np
import pandas as pd

from inputs import FieldYear
from metrics import SeasonMetrics, add_season_columns, gdd_at

DEFAULT_THRESHOLDS: dict[str, float] = {
    # weather (absolute)
    "heavy_rain_mm": 25.0,
    "very_heavy_rain_mm": 40.0,
    "dry_spell_days": 14,
    "dry_spell_mm": 1.0,
    "hot_day_c": 32.0,
    "extreme_hot_day_c": 35.0,
    "cool_period_days": 5,
    "cool_period_c": 15.0,
    # vegetation (relative)
    "ndvi_rise_abs": 0.10,
    "ndvi_dip_abs": 0.08,
    "ndvi_dip_rel": 0.10,
}


@dataclass(frozen=True)
class Event:
    kind: str
    start: pd.Timestamp
    end: pd.Timestamp
    value: float
    unit: str
    detail: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "start": self.start.date().isoformat(),
            "end": self.end.date().isoformat(),
            "value": round(self.value, 4),
            "unit": self.unit,
            "detail": self.detail,
        }


def _runs(mask: pd.Series) -> list[tuple[int, int]]:
    """Inclusive [start, end] positional runs of True values."""

    runs: list[tuple[int, int]] = []
    start: int | None = None
    for position, flag in enumerate(mask.to_numpy()):
        if flag and start is None:
            start = position
        elif not flag and start is not None:
            runs.append((start, position - 1))
            start = None
    if start is not None:
        runs.append((start, len(mask) - 1))
    return runs


def _longest_run(mask: pd.Series, minimum: int) -> tuple[pd.Timestamp, pd.Timestamp, int] | None:
    runs = [run for run in _runs(mask) if run[1] - run[0] + 1 >= minimum]
    if not runs:
        return None
    first, last = max(runs, key=lambda run: run[1] - run[0])
    return mask.index[first], mask.index[last], last - first + 1


def detect_weather_events(frame: pd.DataFrame, thresholds: dict[str, float]) -> list[Event]:
    events: list[Event] = []
    indexed = frame.set_index("date", drop=False)

    heavy = frame[frame["PRECTOTCORR"] >= thresholds["heavy_rain_mm"]]
    for _, row in heavy.sort_values("PRECTOTCORR", ascending=False).iterrows():
        value = float(row["PRECTOTCORR"])
        events.append(
            Event(
                kind="heavy_rain",
                start=row["date"],
                end=row["date"],
                value=value,
                unit="mm/day",
                detail={"very_heavy": value >= thresholds["very_heavy_rain_mm"]},
            )
        )

    dry = _longest_run(
        indexed["PRECTOTCORR"] < thresholds["dry_spell_mm"], int(thresholds["dry_spell_days"])
    )
    if dry is not None:
        start, end, days = dry
        events.append(
            Event(
                kind="dry_spell",
                start=start,
                end=end,
                value=float(days),
                unit="days",
                detail={"threshold_mm": thresholds["dry_spell_mm"]},
            )
        )

    hottest_index = frame["T2M_MAX"].idxmax()
    hottest = frame.loc[hottest_index]
    if float(hottest["T2M_MAX"]) >= thresholds["hot_day_c"]:
        hot_count = int((frame["T2M_MAX"] >= thresholds["hot_day_c"]).sum())
        extreme_count = int((frame["T2M_MAX"] >= thresholds["extreme_hot_day_c"]).sum())
        events.append(
            Event(
                kind="hot_day",
                start=hottest["date"],
                end=hottest["date"],
                value=float(hottest["T2M_MAX"]),
                unit="degC",
                detail={"hot_days": hot_count, "extreme_hot_days": extreme_count},
            )
        )

    cool = _longest_run(
        indexed["tmean_c"] < thresholds["cool_period_c"], int(thresholds["cool_period_days"])
    )
    if cool is not None:
        start, end, days = cool
        window = frame[(frame["date"] >= start) & (frame["date"] <= end)]
        events.append(
            Event(
                kind="cool_period",
                start=start,
                end=end,
                value=float(window["tmean_c"].mean()),
                unit="degC",
                detail={"days": days, "threshold_c": thresholds["cool_period_c"]},
            )
        )

    frost_mask = indexed["T2M_MIN"] < 0.0
    if bool(frost_mask.any()):
        frost_runs = _runs(frost_mask)
        year = indexed.index[0].year
        spring_cutoff = pd.Timestamp(f"{year}-07-01")
        fall_start = pd.Timestamp(f"{year}-08-01")
        spring = [run for run in frost_runs if indexed.index[run[1]] < spring_cutoff]
        fall = [run for run in frost_runs if indexed.index[run[0]] >= fall_start]
        if spring:
            first, last = spring[-1]
            events.append(
                Event(
                    kind="frost",
                    start=indexed.index[first],
                    end=indexed.index[last],
                    value=float(indexed["T2M_MIN"].iloc[first:last + 1].min()),
                    unit="degC",
                    detail={"season": "spring", "frost_days": last - first + 1},
                )
            )
        if fall:
            first, last = fall[0]
            events.append(
                Event(
                    kind="frost",
                    start=indexed.index[first],
                    end=indexed.index[last],
                    value=float(indexed["T2M_MIN"].iloc[first:last + 1].min()),
                    unit="degC",
                    detail={"season": "fall", "frost_days": last - first + 1},
                )
            )
        if not spring and not fall:
            first, last = frost_runs[0]
            events.append(
                Event(
                    kind="frost",
                    start=indexed.index[first],
                    end=indexed.index[last],
                    value=float(indexed["T2M_MIN"].iloc[first:last + 1].min()),
                    unit="degC",
                    detail={"season": "mid", "frost_days": last - first + 1},
                )
            )

    return events


def detect_ndvi_events(field_year: FieldYear, thresholds: dict[str, float]) -> list[Event]:
    scenes = field_year.scenes_in_season
    if not scenes:
        return []

    events: list[Event] = []
    peak = max(scenes, key=lambda scene: scene.mean_ndvi)
    events.append(
        Event(
            kind="ndvi_peak",
            start=peak.scene_date,
            end=peak.scene_date,
            value=peak.mean_ndvi,
            unit="NDVI",
            detail={"cloud_cover_pct": peak.cloud_cover},
        )
    )

    for previous, current in zip(scenes, scenes[1:]):
        delta = current.mean_ndvi - previous.mean_ndvi
        relative = delta / previous.mean_ndvi if previous.mean_ndvi else 0.0
        detail = {
            "from": round(previous.mean_ndvi, 4),
            "to": round(current.mean_ndvi, 4),
            "delta": round(delta, 4),
            "relative": round(relative, 4),
        }
        if delta >= thresholds["ndvi_rise_abs"]:
            events.append(
                Event("ndvi_rise", previous.scene_date, current.scene_date, delta, "NDVI", detail)
            )
        elif delta <= -thresholds["ndvi_dip_abs"] and relative <= -thresholds["ndvi_dip_rel"]:
            events.append(
                Event("ndvi_dip", previous.scene_date, current.scene_date, delta, "NDVI", detail)
            )

    return events


def detect_events(
    field_year: FieldYear,
    metrics: SeasonMetrics,
    thresholds: dict[str, float] | None = None,
) -> list[Event]:
    config = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    frame = add_season_columns(field_year.season)
    events = detect_weather_events(frame, config)
    events.extend(detect_ndvi_events(field_year, config))
    events.sort(key=lambda event: event.start)
    return events


def _event(events: Iterable[Event], kind: str) -> Event | None:
    matches = [event for event in events if event.kind == kind]
    if not matches:
        return None
    if kind in {"heavy_rain"}:
        return max(matches, key=lambda event: event.value)
    if kind in {"ndvi_rise"}:
        return max(matches, key=lambda event: event.value)
    if kind in {"ndvi_dip"}:
        return min(matches, key=lambda event: event.value)
    return matches[0]


def _fmt_date(when: pd.Timestamp) -> str:
    return when.strftime("%d %b")


def build_captions(
    field_year: FieldYear,
    metrics: SeasonMetrics,
    events: list[Event],
    thresholds: dict[str, float] | None = None,
    limit: int = 6,
) -> list[str]:
    """Short, number-bearing sentences ordered by interpretive importance."""

    config = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    captions: list[str] = []
    frame = add_season_columns(field_year.season)

    peak = _event(events, "ndvi_peak")
    if peak is not None:
        captions.append(
            f"NDVI peaks at {peak.value:.2f} on {_fmt_date(peak.start)}, "
            f"{gdd_at(frame, peak.start):.0f} GDD into a {metrics.gdd_total:.0f} GDD season "
            f"(NDVI and GDD panels)."
        )

    rise = _event(events, "ndvi_rise")
    if rise is not None:
        detail = rise.detail
        captions.append(
            f"Rapid green-up between {_fmt_date(rise.start)} and {_fmt_date(rise.end)}: NDVI "
            f"{detail['from']:.2f} to {detail['to']:.2f}, {rise.value:+.2f} (NDVI panel)."
        )

    dip = _event(events, "ndvi_dip")
    if dip is not None:
        detail = dip.detail
        captions.append(
            f"Season-end decline between {_fmt_date(dip.start)} and {_fmt_date(dip.end)}: "
            f"NDVI {detail['from']:.2f} to {detail['to']:.2f}, "
            f"{detail['relative'] * 100:.0f}% (NDVI panel)."
        )

    rain = _event(events, "heavy_rain")
    if rain is not None:
        captions.append(
            f"Wettest day {_fmt_date(rain.start)}: {rain.value:.0f} mm; "
            f"{metrics.precip_total_mm:.0f} mm fell across {metrics.days} days, "
            f"{metrics.precip_wet_days} of them wet (precipitation panel)."
        )
    else:
        captions.append(
            f"{metrics.precip_total_mm:.0f} mm fell across {metrics.days} days, "
            f"{metrics.precip_wet_days} of them wet; no day reached "
            f"{config['heavy_rain_mm']:.0f} mm (precipitation panel)."
        )

    dry = _event(events, "dry_spell")
    if dry is not None:
        captions.append(
            f"Longest dry spell {_fmt_date(dry.start)} to {_fmt_date(dry.end)}: "
            f"{int(dry.value)} days under {dry.detail['threshold_mm']:.0f} mm/day "
            f"(precipitation panel)."
        )

    hot = _event(events, "hot_day")
    if hot is not None:
        captions.append(
            f"Hottest day {_fmt_date(hot.start)} at {hot.value:.1f} °C, with "
            f"{hot.detail['hot_days']} days at or above {config['hot_day_c']:.0f} °C "
            f"(temperature panel)."
        )

    cool = _event(events, "cool_period")
    if cool is not None:
        captions.append(
            f"Coolest stretch {_fmt_date(cool.start)} to {_fmt_date(cool.end)}: "
            f"{cool.detail['days']} days averaging {cool.value:.1f} °C "
            f"(temperature panel)."
        )

    return captions[:limit]


def short_label(event: Event) -> str:
    """A compact annotation label for the panel that owns the event."""

    if event.kind == "heavy_rain":
        return f"{event.value:.0f} mm"
    if event.kind == "dry_spell":
        return f"{int(event.value)}-day dry spell"
    if event.kind == "hot_day":
        return f"{event.value:.1f} \u00b0C"
    if event.kind == "cool_period":
        return f"{int(event.detail['days'])} cool days"
    if event.kind == "frost":
        return "frost"
    if event.kind == "ndvi_peak":
        return f"peak {event.value:.2f}"
    if event.kind == "ndvi_rise":
        return f"+{event.value:.2f}"
    if event.kind == "ndvi_dip":
        return f"{event.value:.2f}"
    return event.kind
