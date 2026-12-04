"""Render the four-panel field-season dashboard.

One shared date axis, four panels, one caption strip. Every number on the page
comes from ``inputs``/``metrics``/``events``; this module only positions them.
"""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Sequence

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from events import Event, short_label  # noqa: E402
from inputs import FieldYear  # noqa: E402
from metrics import SeasonMetrics, add_season_columns, per_scene_gdd  # noqa: E402
from metrics import GDD_BASE_C, GDD_CAP_C  # noqa: E402

INK = "#1f2933"
MUTED = "#52606d"
RULE = "#cbd2d9"

NDVI_COLOR = "#1b7f3b"
PRECIP_COLOR = "#4a90d9"
PRECIP_CUM_COLOR = "#1f4e79"
TMAX_COLOR = "#c0392b"
TMIN_COLOR = "#2e86c1"
BAND_COLOR = "#f0b27a"
GDD_COLOR = "#b7791f"
SCENE_RULE = "#8d99ae"
GAP_COLOR = "#d9dde3"

FONT = {
    "title": 18.0,
    "panel": 13.5,
    "axis": 11.5,
    "tick": 11.0,
    "annot": 9.5,
    "caption": 11.0,
    "footer": 8.5,
    "legend": 9.0,
}


def _style_axes(ax: plt.Axes) -> None:
    ax.set_facecolor("white")
    ax.grid(axis="y", color=RULE, linewidth=0.6, alpha=0.7)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(RULE)
    ax.tick_params(colors=MUTED, labelsize=FONT["tick"], length=3)


def _panel_title(ax: plt.Axes, text: str, subtitle: str | None = None) -> None:
    ax.set_title(text, loc="left", fontsize=FONT["panel"], color=INK, fontweight="bold", pad=6)
    if subtitle:
        ax.text(
            1.0,
            1.02,
            subtitle,
            transform=ax.transAxes,
            ha="right",
            va="bottom",
            fontsize=FONT["legend"],
            color=MUTED,
        )


def _annotate(ax: plt.Axes, when: pd.Timestamp, value: float, text: str,
              offset: tuple[float, float], ha: str = "left") -> None:
    ax.annotate(
        text,
        xy=(mdates.date2num(when), value),
        xytext=offset,
        textcoords="offset points",
        ha=ha,
        va="center",
        fontsize=FONT["annot"],
        color=INK,
        clip_on=False,
        bbox=dict(boxstyle="round,pad=0.28", facecolor="white", edgecolor=RULE, linewidth=0.7, alpha=0.92),
        arrowprops=dict(arrowstyle="-", color=MUTED, linewidth=0.7, shrinkA=0, shrinkB=2),
        zorder=6,
    )


def _scene_gap_spans(dates: Sequence[pd.Timestamp], start: pd.Timestamp,
                     end: pd.Timestamp, minimum_days: int = 25) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Stretches of the season with no Sentinel scene, for honest gap shading."""

    spans: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    if not dates:
        return [(start, end)]
    if (dates[0] - start).days >= minimum_days:
        spans.append((start, dates[0]))
    for previous, current in zip(dates, dates[1:]):
        if (current - previous).days >= minimum_days:
            spans.append((previous, current))
    if (end - dates[-1]).days >= minimum_days:
        spans.append((dates[-1], end))
    return spans


def _draw_scene_rules(axes: Sequence[plt.Axes], dates: Sequence[pd.Timestamp]) -> None:
    for ax in axes:
        for when in dates:
            ax.axvline(when, color=SCENE_RULE, linewidth=0.7, linestyle=(0, (2, 3)), alpha=0.55, zorder=0)


def render_dashboard(
    field_year: FieldYear,
    metrics: SeasonMetrics,
    events: list[Event],
    captions: list[str],
    out_png: Path,
    ndvi_full_scale: bool = False,
    dpi: int = 130,
) -> Path:
    scenes = list(field_year.scenes_in_season)
    if not scenes:
        raise ValueError("No Sentinel scenes fall inside the season window.")

    frame = add_season_columns(field_year.season)
    season_start = frame["date"].min()
    season_end = frame["date"].max()
    scene_dates = [scene.scene_date for scene in scenes]
    scene_ndvi = [scene.mean_ndvi for scene in scenes]
    gdd_lookup = per_scene_gdd(frame, scene_dates)

    fig = plt.figure(figsize=(12.6, 12.4), dpi=dpi, facecolor="white")
    grid = fig.add_gridspec(
        5,
        1,
        height_ratios=[3.0, 2.0, 2.5, 2.2, 2.2],
        hspace=0.34,
        left=0.085,
        right=0.925,
        top=0.905,
        bottom=0.09,
    )
    ax_ndvi = fig.add_subplot(grid[0])
    ax_rain = fig.add_subplot(grid[1], sharex=ax_ndvi)
    ax_temp = fig.add_subplot(grid[2], sharex=ax_ndvi)
    ax_gdd = fig.add_subplot(grid[3], sharex=ax_ndvi)
    ax_caption = fig.add_subplot(grid[4])
    ax_caption.axis("off")

    for ax in (ax_ndvi, ax_rain, ax_temp, ax_gdd):
        _style_axes(ax)

    # ---- title -----------------------------------------------------------
    location = field_year.county or field_year.farm
    title = f"{field_year.field_id} \u00b7 {field_year.year} \u00b7 {field_year.cdl_crop}"
    fig.text(0.085, 0.978, title, fontsize=FONT["title"], fontweight="bold", color=INK, ha="left")
    acres = f"{field_year.area_acres:,.0f} acres \u00b7 " if field_year.area_acres else ""
    subtitle = (
        f"{acres}{location} \u00b7 {field_year.cdl_crop} on {field_year.cdl_purity:.1f}% of "
        f"CDL pixels \u00b7 Sentinel-2 NDVI + NASA POWER daily weather"
    )
    fig.text(0.085, 0.951, subtitle, fontsize=FONT["legend"] + 1.0, color=MUTED, ha="left")

    # ---- panel 1: NDVI ---------------------------------------------------
    gap_spans = _scene_gap_spans(scene_dates, season_start, season_end)
    first_gap = True
    for gap_start, gap_end in gap_spans:
        ax_ndvi.axvspan(gap_start, gap_end, color=GAP_COLOR, alpha=0.5, linewidth=0, zorder=0,
                        label="no Sentinel scene" if first_gap else None)
        first_gap = False

    ax_ndvi.plot(scene_dates, scene_ndvi, color=NDVI_COLOR, linewidth=2.0, marker="o",
                 markersize=7, markerfacecolor="white", markeredgewidth=2.0, zorder=4,
                 label="field-mean NDVI")

    peak = max(scenes, key=lambda scene: scene.mean_ndvi)
    _annotate(ax_ndvi, peak.scene_date, peak.mean_ndvi, f"peak {peak.mean_ndvi:.2f}",
              offset=(14, 12), ha="left")

    rises = [event for event in events if event.kind == "ndvi_rise"]
    if rises:
        biggest = max(rises, key=lambda event: event.value)
        _annotate(ax_ndvi, biggest.start, biggest.detail["from"],
                  f"+{biggest.value:.2f} by {biggest.end:%d %b}",
                  offset=(6, 26), ha="left")

    dips = [event for event in events if event.kind == "ndvi_dip"]
    if dips:
        deepest = min(dips, key=lambda event: event.value)
        _annotate(ax_ndvi, deepest.end, deepest.detail["to"],
                  f"{deepest.value:.2f} ({deepest.detail['relative'] * 100:.0f}%)",
                  offset=(-12, 24), ha="right")

    ndvi_top = max(0.6, np.ceil(max(scene_ndvi) * 10) / 10 + 0.08)
    ax_ndvi.set_ylim(0, 1.0 if ndvi_full_scale else min(1.0, ndvi_top))
    ax_ndvi.set_yticks(np.arange(0, ax_ndvi.get_ylim()[1] + 0.001, 0.2 if ndvi_full_scale else 0.1))
    ax_ndvi.set_ylabel("NDVI (field mean)", fontsize=FONT["axis"], color=INK)
    _panel_title(
        ax_ndvi,
        "01 \u00b7 NDVI \u2014 vegetation vigour",
        f"{len(scenes)} scene{'' if len(scenes) == 1 else 's'} in season \u00b7 "
        f"{len(field_year.scenes) - len(scenes)} outside window",
    )
    ax_ndvi.legend(loc="upper left", frameon=False, fontsize=FONT["legend"], ncol=2)

    # ---- panel 2: precipitation -----------------------------------------
    ax_rain.bar(frame["date"], frame["PRECTOTCORR"], width=0.85, color=PRECIP_COLOR,
                linewidth=0, zorder=3, label="daily rain")
    rain_cum = ax_rain.twinx()
    rain_cum.plot(frame["date"], frame["precip_cum_mm"], color=PRECIP_CUM_COLOR, linewidth=1.8,
                  zorder=4, label="cumulative")
    rain_cum.set_ylabel("Cumulative (mm)", fontsize=FONT["axis"] - 0.5, color=PRECIP_CUM_COLOR)
    rain_cum.tick_params(axis="y", colors=PRECIP_CUM_COLOR, labelsize=FONT["tick"])
    rain_cum.spines["top"].set_visible(False)
    rain_cum.spines["right"].set_color(PRECIP_CUM_COLOR)
    rain_cum.set_ylim(0, max(metrics.precip_total_mm * 1.3, 10))
    ax_rain.set_ylim(0, max(60.0, metrics.precip_max_mm * 1.45))

    rains = sorted([event for event in events if event.kind == "heavy_rain"],
                   key=lambda event: event.value, reverse=True)
    for rank, event in enumerate(rains[:2]):
        if rank == 0:
            _annotate(ax_rain, event.start, event.value, short_label(event),
                      offset=(9, 16), ha="left")
        else:
            _annotate(ax_rain, event.start, event.value, short_label(event),
                      offset=(-9, 14), ha="right")

    dry = next((event for event in events if event.kind == "dry_spell"), None)
    if dry is not None:
        ax_rain.axvspan(dry.start, dry.end, color="#f6d365", alpha=0.30, linewidth=0, zorder=1)
        ax_rain.text(
            0.5 * (mdates.date2num(dry.start) + mdates.date2num(dry.end)),
            ax_rain.get_ylim()[1] * 0.72,
            f"{int(dry.value)}-day dry spell",
            ha="center", va="center", fontsize=FONT["annot"], color="#8a6d1d",
            bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor="none", alpha=0.88),
        )

    ax_rain.set_ylabel("Daily rain (mm)", fontsize=FONT["axis"], color=INK)
    _panel_title(ax_rain, "02 \u00b7 Precipitation \u2014 water supply",
                 f"{metrics.precip_total_mm:.0f} mm season total \u00b7 "
                 f"{metrics.precip_wet_days} wet days")
    handles = [
        Patch(facecolor=PRECIP_COLOR, label="daily rain"),
        Line2D([0], [0], color=PRECIP_CUM_COLOR, linewidth=1.8, label="cumulative (right)"),
    ]
    ax_rain.legend(handles=handles, loc="upper left", frameon=False, fontsize=FONT["legend"], ncol=2)

    # ---- panel 3: temperature -------------------------------------------
    ax_temp.fill_between(frame["date"], frame["T2M_MIN"], frame["T2M_MAX"],
                         color=BAND_COLOR, alpha=0.35, linewidth=0, label="min\u2013max band")
    ax_temp.plot(frame["date"], frame["T2M_MAX"], color=TMAX_COLOR, linewidth=1.5, label="daily max")
    ax_temp.plot(frame["date"], frame["T2M_MIN"], color=TMIN_COLOR, linewidth=1.5, label="daily min")
    ax_temp.set_ylim(min(-6.0, metrics.tmin_min_c - 2.0), max(40.0, metrics.tmax_max_c + 7.0))
    ax_temp.axhline(32, color=TMAX_COLOR, linewidth=0.8, linestyle=(0, (4, 3)), alpha=0.6)
    ax_temp.axhline(0, color=TMIN_COLOR, linewidth=0.8, linestyle=(0, (4, 3)), alpha=0.6)
    label_x = season_end - pd.Timedelta(days=6)
    ax_temp.text(label_x, 32, "32 \u00b0C", va="bottom", ha="right",
                 fontsize=FONT["annot"] - 0.5, color=TMAX_COLOR)
    ax_temp.text(label_x, 0, "0 \u00b0C", va="bottom", ha="right",
                 fontsize=FONT["annot"] - 0.5, color=TMIN_COLOR)

    hot = next((event for event in events if event.kind == "hot_day"), None)
    if hot is not None:
        position = (hot.start - season_start) / (season_end - season_start)
        if position > 0.6:
            _annotate(ax_temp, hot.start, hot.value,
                      f"{hot.value:.1f} \u00b0C \u00b7 {hot.detail['hot_days']} hot days",
                      offset=(-10, 16), ha="right")
        else:
            _annotate(ax_temp, hot.start, hot.value,
                      f"{hot.value:.1f} \u00b0C \u00b7 {hot.detail['hot_days']} hot days",
                      offset=(10, 18), ha="left")

    cool = next((event for event in events if event.kind == "cool_period"), None)
    if cool is not None:
        ax_temp.axvspan(cool.start, cool.end, color=TMIN_COLOR, alpha=0.16, linewidth=0, zorder=1)

    ax_temp.set_ylabel("Air temperature (\u00b0C)", fontsize=FONT["axis"], color=INK)
    _panel_title(ax_temp, "03 \u00b7 Temperature and extremes",
                 f"mean {metrics.tmean_mean_c:.1f} \u00b0C \u00b7 min {metrics.tmin_min_c:.1f} \u00b7 "
                 f"max {metrics.tmax_max_c:.1f}")
    ax_temp.legend(loc="upper left", frameon=False, fontsize=FONT["legend"], ncol=3)

    # ---- panel 4: cumulative GDD ----------------------------------------
    gdd_top = metrics.gdd_total * 1.12
    ax_gdd.fill_between(frame["date"], 0, frame["gdd_cum"], color=GDD_COLOR, alpha=0.16, linewidth=0)
    ax_gdd.plot(frame["date"], frame["gdd_cum"], color=GDD_COLOR, linewidth=2.2, zorder=3)
    ax_gdd.set_ylim(0, gdd_top)
    ax_gdd.axhline(metrics.gdd_half_value, color=GDD_COLOR, linewidth=0.8,
                   linestyle=(0, (3, 3)), alpha=0.55)
    ax_gdd.text(season_end, metrics.gdd_half_value,
                f"50% of season GDD on {metrics.gdd_half_date:%d %b}  ",
                va="top", ha="right", fontsize=FONT["annot"] - 0.5, color=GDD_COLOR)

    scene_gdd = [gdd_lookup[when] for when in scene_dates]
    ax_gdd.scatter(scene_dates, scene_gdd, s=28, facecolor="white", edgecolor=GDD_COLOR,
                   linewidth=1.6, zorder=5, label="at NDVI scene")
    ax_gdd.annotate(
        f"{metrics.gdd_total:.0f} GDD",
        xy=(season_end, metrics.gdd_total),
        xytext=(-8, -16),
        textcoords="offset points",
        ha="right", va="top",
        fontsize=FONT["annot"] + 0.5, color=GDD_COLOR, fontweight="bold",
    )
    ax_gdd.set_ylabel("Cumulative GDD (\u00b0C\u00b7d)", fontsize=FONT["axis"], color=INK)
    _panel_title(
        ax_gdd,
        "04 \u00b7 Cumulative GDD \u2014 heat accumulation",
        f"base {GDD_BASE_C:.0f} \u00b0C, cap {GDD_CAP_C:.0f} \u00b0C, "
        f"from {season_start.day} {season_start:%b}",
    )
    ax_gdd.legend(loc="upper left", frameon=False, fontsize=FONT["legend"])

    # ---- shared axis -----------------------------------------------------
    axes = (ax_ndvi, ax_rain, ax_temp, ax_gdd)
    _draw_scene_rules(axes, scene_dates)
    for ax in axes[:-1]:
        ax.tick_params(labelbottom=False)
    ax_gdd.xaxis.set_major_locator(mdates.MonthLocator(bymonth=range(season_start.month, season_end.month + 1)))
    ax_gdd.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax_gdd.tick_params(axis="x", labelsize=FONT["tick"] + 0.5)
    ax_gdd.set_xlim(season_start - pd.Timedelta(days=2), season_end + pd.Timedelta(days=2))

    # ---- captions --------------------------------------------------------
    ax_caption.text(0.0, 1.0, "What this season shows", transform=ax_caption.transAxes,
                    fontsize=FONT["panel"], fontweight="bold", color=INK, va="top")
    bullet_lines: list[str] = []
    for caption in captions:
        wrapped = textwrap.wrap(caption, width=118)
        bullet_lines.append("\u2022 " + wrapped[0])
        bullet_lines.extend("  " + line for line in wrapped[1:])
    ax_caption.text(0.0, 0.79, "\n".join(bullet_lines), transform=ax_caption.transAxes,
                    fontsize=FONT["caption"], color=INK, va="top", linespacing=1.5)

    # ---- footer ----------------------------------------------------------
    fig.text(
        0.085, 0.032,
        f"Growing season {season_start:%d %b} \u2013 {season_end:%d %b} {field_year.year}  \u00b7  "
        f"vertical rules mark Sentinel NDVI scene dates  \u00b7  "
        f"{len(field_year.scenes)} scenes acquired, {len(scenes)} inside the window",
        fontsize=FONT["footer"], color=MUTED, ha="left",
    )
    fig.text(
        0.085, 0.012,
        f"Sources: Sentinel-2 L2A NDVI (SCL cloud-masked, data-pipeline) \u00b7 "
        f"NASA POWER daily weather ({metrics.days} days) \u00b7 "
        f"CDL {field_year.year} ({field_year.cdl_crop} {field_year.cdl_purity:.1f}%) \u00b7 "
        f"field boundary {field_year.field_id}",
        fontsize=FONT["footer"], color=MUTED, ha="left",
    )

    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=dpi, facecolor="white", bbox_inches=None)
    plt.close(fig)
    return out_png
