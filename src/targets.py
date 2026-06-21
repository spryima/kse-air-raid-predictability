from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class RegionIntervalIndex:
    starts_ns: np.ndarray
    ends_ns: np.ndarray
    cumulative_duration_ns: np.ndarray


def build_interval_index(group: pd.DataFrame) -> RegionIntervalIndex:
    ordered = group.sort_values("started_at")
    starts = ordered["started_at"].astype("int64").to_numpy()
    ends = ordered["finished_at"].astype("int64").to_numpy()
    durations = ends - starts
    cumulative = np.concatenate(([0], np.cumsum(durations, dtype=np.int64)))
    return RegionIntervalIndex(starts, ends, cumulative)


def active_state_at(index: RegionIntervalIndex, timestamps: pd.DatetimeIndex) -> np.ndarray:
    """Return whether [start, end) is active at each timestamp."""
    t_ns = timestamps.asi8
    candidate = np.searchsorted(index.starts_ns, t_ns, side="right") - 1
    active = np.zeros(len(timestamps), dtype=bool)
    valid = candidate >= 0
    active[valid] = t_ns[valid] < index.ends_ns[candidate[valid]]
    return active


def onset_target(
    index: RegionIntervalIndex,
    timestamps: pd.DatetimeIndex,
    horizon_hours: int,
) -> np.ndarray:
    """Target is 1 iff an onset occurs in the open-left, closed-right window.

    Specifically, y(t)=1 when an onset is in (t, t+horizon].
    """
    t_ns = timestamps.asi8
    horizon_ns = pd.Timedelta(hours=horizon_hours).value
    left = np.searchsorted(index.starts_ns, t_ns, side="right")
    right = np.searchsorted(index.starts_ns, t_ns + horizon_ns, side="right")
    return (right > left).astype(np.int8)


def time_to_next_onset_hours(
    index: RegionIntervalIndex,
    timestamps: pd.DatetimeIndex,
) -> np.ndarray:
    t_ns = timestamps.asi8
    pos = np.searchsorted(index.starts_ns, t_ns, side="right")
    result = np.full(len(timestamps), np.nan, dtype=float)
    observed = pos < len(index.starts_ns)
    result[observed] = (
        index.starts_ns[pos[observed]] - t_ns[observed]
    ) / pd.Timedelta(hours=1).value
    return result


def onset_count_in_lookback(
    index: RegionIntervalIndex,
    timestamps: pd.DatetimeIndex,
    lookback_hours: int,
) -> np.ndarray:
    """Count onsets in (t-lookback, t], using no information after t."""
    t_ns = timestamps.asi8
    lower = t_ns - pd.Timedelta(hours=lookback_hours).value
    left = np.searchsorted(index.starts_ns, lower, side="right")
    right = np.searchsorted(index.starts_ns, t_ns, side="right")
    return (right - left).astype(np.int32)


def hours_since_last_onset(
    index: RegionIntervalIndex,
    timestamps: pd.DatetimeIndex,
) -> np.ndarray:
    t_ns = timestamps.asi8
    pos = np.searchsorted(index.starts_ns, t_ns, side="right") - 1
    result = np.full(len(timestamps), np.nan, dtype=float)
    observed = pos >= 0
    result[observed] = (
        t_ns[observed] - index.starts_ns[pos[observed]]
    ) / pd.Timedelta(hours=1).value
    return result


def cumulative_active_ns_at(
    index: RegionIntervalIndex,
    timestamps: pd.DatetimeIndex,
) -> np.ndarray:
    """Cumulative active duration in [first onset, t), exact to timestamp t."""
    t_ns = timestamps.asi8
    completed = np.searchsorted(index.ends_ns, t_ns, side="right")
    total = index.cumulative_duration_ns[completed].copy()

    candidate = completed
    valid = candidate < len(index.starts_ns)
    active_partial = valid.copy()
    active_partial[valid] &= index.starts_ns[candidate[valid]] < t_ns[valid]
    active_partial[valid] &= t_ns[valid] < index.ends_ns[candidate[valid]]
    total[active_partial] += (
        t_ns[active_partial] - index.starts_ns[candidate[active_partial]]
    )
    return total


def active_minutes_in_lookback(
    index: RegionIntervalIndex,
    timestamps: pd.DatetimeIndex,
    lookback_hours: int,
) -> np.ndarray:
    earlier = timestamps - pd.Timedelta(hours=lookback_hours)
    duration_ns = (
        cumulative_active_ns_at(index, timestamps)
        - cumulative_active_ns_at(index, earlier)
    )
    return duration_ns / pd.Timedelta(minutes=1).value


def assign_reporting_period(
    timestamps: pd.Series,
    period_config: dict,
) -> pd.Series:
    result = pd.Series("unassigned", index=timestamps.index, dtype="object")
    for name, bounds in period_config.items():
        start = pd.Timestamp(bounds["start"])
        end = pd.Timestamp(bounds["end"]) if bounds.get("end") else None
        mask = timestamps >= start
        if end is not None:
            mask &= timestamps < end
        result.loc[mask] = name
    return result


def build_hourly_panel(
    union_intervals: pd.DataFrame,
    panel_start: pd.Timestamp,
    observation_end: pd.Timestamp,
    horizon_hours: int,
    frequency: str,
    reporting_periods: dict,
    timezone: str,
    include_history_features: bool = True,
) -> pd.DataFrame:
    """Create an hourly panel and enforce right-censoring at construction time."""
    panel_start = pd.Timestamp(panel_start)
    observation_end = pd.Timestamp(observation_end)
    if panel_start.tzinfo is None or observation_end.tzinfo is None:
        raise ValueError("panel_start and observation_end must be timezone-aware")

    last_prediction = observation_end - pd.Timedelta(hours=horizon_hours)
    timestamps = pd.date_range(
        panel_start.ceil(frequency),
        last_prediction.floor(frequency),
        freq=frequency,
        tz="UTC",
    )
    pieces: list[pd.DataFrame] = []

    for oblast, group in union_intervals.groupby("oblast", sort=True):
        index = build_interval_index(group)
        local = timestamps.tz_convert(timezone)
        frame = pd.DataFrame(
            {
                "timestamp": timestamps,
                "oblast": oblast,
                "is_active": active_state_at(index, timestamps),
                "target_6h": onset_target(index, timestamps, horizon_hours),
                "hours_to_next_onset": time_to_next_onset_hours(index, timestamps),
                "hour": local.hour.astype(np.int8),
                "weekday": local.weekday.astype(np.int8),
                "month": local.month.astype(np.int8),
            }
        )
        frame["is_clear"] = ~frame["is_active"]
        if include_history_features:
            frame["hours_since_last_onset"] = hours_since_last_onset(index, timestamps)
            frame["onsets_prev_24h"] = onset_count_in_lookback(index, timestamps, 24)
            frame["onsets_prev_7d"] = onset_count_in_lookback(index, timestamps, 24 * 7)
            frame["active_minutes_prev_24h"] = active_minutes_in_lookback(
                index, timestamps, 24
            )
            frame["active_minutes_prev_7d"] = active_minutes_in_lookback(
                index, timestamps, 24 * 7
            )
        pieces.append(frame)

    panel = pd.concat(pieces, ignore_index=True)
    panel["reporting_period"] = assign_reporting_period(
        panel["timestamp"], reporting_periods
    )
    panel.sort_values(["timestamp", "oblast"], inplace=True)
    panel.reset_index(drop=True, inplace=True)
    return panel


def compare_target_populations(
    panel: pd.DataFrame,
    minimum_positives: int,
    minimum_negatives: int,
) -> pd.DataFrame:
    rows: list[dict] = []
    for (oblast, period), group in panel.groupby(["oblast", "reporting_period"]):
        if period == "unassigned":
            continue
        all_y = group["target_6h"]
        eligible = group.loc[group["is_clear"]]
        clear_y = eligible["target_6h"]
        observed_next = eligible["hours_to_next_onset"].dropna()
        clear_pos = int(clear_y.sum())
        clear_neg = int((1 - clear_y).sum())
        rows.append(
            {
                "oblast": oblast,
                "reporting_period": period,
                "total_oblast_hours": len(group),
                "clear_state_eligible_hours": len(eligible),
                "excluded_active_hours": int(group["is_active"].sum()),
                "excluded_active_pct": 100 * group["is_active"].mean(),
                "all_positive_count": int(all_y.sum()),
                "all_negative_count": int((1 - all_y).sum()),
                "all_prevalence": float(all_y.mean()),
                "clear_positive_count": clear_pos,
                "clear_negative_count": clear_neg,
                "clear_prevalence": float(clear_y.mean()) if len(clear_y) else np.nan,
                "median_hours_to_next_onset_clear": (
                    float(observed_next.median()) if len(observed_next) else np.nan
                ),
                "clear_hours_with_observed_next_onset": len(observed_next),
                "usable_clear_state_sample": (
                    clear_pos >= minimum_positives and clear_neg >= minimum_negatives
                ),
            }
        )
    return pd.DataFrame(rows).sort_values(["reporting_period", "oblast"])
