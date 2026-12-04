"""Seasonal weather metrics for one field-year.

One definition of GDD and one aligned daily table feed every panel, so the
four plots can never disagree about a date or an accumulation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd

from inputs import FieldYear

GDD_BASE_C = 10.0
GDD_CAP_C = 30.0


def gdd_daily(tmean: pd.Series, base: float = GDD_BASE_C, cap: float = GDD_CAP_C) -> pd.Series:
    """Daily growing degree days: ``max(0, min(Tmean, cap) - base)``."""

    capped = np.minimum(tmean.astype("float64"), cap)
    return (capped - base).clip(lower=0.0)


def add_season_columns(season: pd.DataFrame, base: float = GDD_BASE_C, cap: float = GDD_CAP_C) -> pd.DataFrame:
    """Return the season frame with GDD and cumulative precipitation columns."""

    frame = season.copy()
    frame["tmean_c"] = (frame["T2M_MAX"].astype("float64") + frame["T2M_MIN"].astype("float64")) / 2.0
    frame["gdd"] = gdd_daily(frame["tmean_c"], base=base, cap=cap)
    frame["gdd_cum"] = frame["gdd"].cumsum()
    frame["precip_cum_mm"] = frame["PRECTOTCORR"].astype("float64").cumsum()
    return frame


@dataclass(frozen=True)
class SeasonMetrics:
    """Threshold-free season statistics, plus the aligned daily frame."""

    days: int
    gdd_total: float
    gdd_half_date: pd.Timestamp
    gdd_half_value: float
    precip_total_mm: float
    precip_wet_days: int
    precip_max_mm: float
    precip_max_date: pd.Timestamp
    tmax_max_c: float
    tmax_max_date: pd.Timestamp
    tmin_min_c: float
    tmin_min_date: pd.Timestamp
    tmean_mean_c: float

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        for key in ("gdd_half_date", "precip_max_date", "tmax_max_date", "tmin_min_date"):
            payload[key] = payload[key].date().isoformat()
        return payload


def align_ndvi(season: pd.DataFrame, field_year: FieldYear) -> pd.DataFrame:
    """Join Sentinel scene means onto the daily axis by date.

    Scenes outside the season window stay out of the frame; the caller reports
    them separately so a pre-season scene is never silently plotted at the edge.
    """

    frame = add_season_columns(season)
    frame["ndvi"] = np.nan
    lookup = {scene.scene_date: scene.mean_ndvi for scene in field_year.scenes}
    frame["ndvi"] = frame["date"].map(lookup)
    return frame


def summarize(season: pd.DataFrame) -> SeasonMetrics:
    frame = add_season_columns(season)
    if frame.empty:
        raise ValueError("Cannot summarize an empty season.")

    gdd_total = float(frame["gdd_cum"].iloc[-1])
    half_target = gdd_total / 2.0
    half_row = frame[frame["gdd_cum"] >= half_target].iloc[0]

    precip_max_index = frame["PRECTOTCORR"].idxmax()
    tmax_index = frame["T2M_MAX"].idxmax()
    tmin_index = frame["T2M_MIN"].idxmin()

    return SeasonMetrics(
        days=int(len(frame)),
        gdd_total=gdd_total,
        gdd_half_date=frame.loc[half_row.name, "date"],
        gdd_half_value=float(half_row["gdd_cum"]),
        precip_total_mm=float(frame["PRECTOTCORR"].sum()),
        precip_wet_days=int((frame["PRECTOTCORR"] >= 1.0).sum()),
        precip_max_mm=float(frame.loc[precip_max_index, "PRECTOTCORR"]),
        precip_max_date=frame.loc[precip_max_index, "date"],
        tmax_max_c=float(frame.loc[tmax_index, "T2M_MAX"]),
        tmax_max_date=frame.loc[tmax_index, "date"],
        tmin_min_c=float(frame.loc[tmin_index, "T2M_MIN"]),
        tmin_min_date=frame.loc[tmin_index, "date"],
        tmean_mean_c=float(frame["T2M"].mean()),
    )


def gdd_at(frame: pd.DataFrame, when: pd.Timestamp) -> float:
    """Cumulative GDD on or before ``when`` (0.0 when the date precedes the season)."""

    subset = frame[frame["date"] <= when]
    if subset.empty:
        return 0.0
    return float(subset["gdd_cum"].iloc[-1])


def per_scene_gdd(frame: pd.DataFrame, scene_dates: list[pd.Timestamp]) -> dict[pd.Timestamp, float]:
    return {when: gdd_at(frame, when) for when in scene_dates}
