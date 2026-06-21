import numpy as np
import pandas as pd

from src.targets import (
    active_minutes_in_lookback,
    active_state_at,
    build_hourly_panel,
    build_interval_index,
    onset_count_in_lookback,
    onset_target,
)


def index_for(intervals):
    return build_interval_index(
        pd.DataFrame(
            {
                "started_at": pd.to_datetime([x[0] for x in intervals], utc=True),
                "finished_at": pd.to_datetime([x[1] for x in intervals], utc=True),
            }
        )
    )


def test_start_end_boundary_uses_half_open_intervals():
    index = index_for([("2025-01-01T01:00:00Z", "2025-01-01T03:00:00Z")])
    times = pd.DatetimeIndex(
        pd.to_datetime(
            [
                "2025-01-01T00:59:59Z",
                "2025-01-01T01:00:00Z",
                "2025-01-01T02:59:59Z",
                "2025-01-01T03:00:00Z",
            ],
            utc=True,
        )
    )
    assert active_state_at(index, times).tolist() == [False, True, True, False]


def test_target_window_is_open_left_closed_right():
    index = index_for(
        [
            ("2025-01-01T00:00:00Z", "2025-01-01T00:30:00Z"),
            ("2025-01-01T06:00:00Z", "2025-01-01T07:00:00Z"),
            ("2025-01-01T06:00:01Z", "2025-01-01T07:00:01Z"),
        ]
    )
    times = pd.DatetimeIndex([pd.Timestamp("2025-01-01T00:00:00Z")])
    # The onset exactly at t is excluded; the onset exactly at t+6h is included.
    assert onset_target(index, times, 6).tolist() == [1]

    only_at_t = index_for([("2025-01-01T00:00:00Z", "2025-01-01T00:30:00Z")])
    assert onset_target(only_at_t, times, 6).tolist() == [0]

    only_after = index_for([("2025-01-01T06:00:01Z", "2025-01-01T07:00:00Z")])
    assert onset_target(only_after, times, 6).tolist() == [0]


def test_history_features_do_not_use_future_onsets():
    index = index_for(
        [
            ("2025-01-01T01:00:00Z", "2025-01-01T02:00:00Z"),
            ("2025-01-02T01:00:00Z", "2025-01-02T02:00:00Z"),
        ]
    )
    times = pd.DatetimeIndex([pd.Timestamp("2025-01-01T12:00:00Z")])
    assert onset_count_in_lookback(index, times, 24).tolist() == [1]
    assert active_minutes_in_lookback(index, times, 24).tolist() == [60.0]


def test_active_state_eligibility_is_clear_only():
    index = index_for([("2025-01-01T01:00:00Z", "2025-01-01T03:00:00Z")])
    times = pd.date_range("2025-01-01T00:00:00Z", periods=4, freq="h")
    eligible = ~active_state_at(index, times)
    assert eligible.tolist() == [True, False, False, True]


def test_right_censoring_removes_last_horizon_hours():
    union = pd.DataFrame(
        {
            "oblast": ["A"],
            "started_at": pd.to_datetime(["2025-01-01T01:00:00Z"], utc=True),
            "finished_at": pd.to_datetime(["2025-01-01T02:00:00Z"], utc=True),
        }
    )
    panel = build_hourly_panel(
        union_intervals=union,
        panel_start=pd.Timestamp("2025-01-01T00:00:00Z"),
        observation_end=pd.Timestamp("2025-01-02T00:00:00Z"),
        horizon_hours=6,
        frequency="1h",
        reporting_periods={
            "period": {"start": "2025-01-01T00:00:00Z", "end": None}
        },
        timezone="Europe/Kyiv",
        include_history_features=False,
    )
    assert panel["timestamp"].max() == pd.Timestamp("2025-01-01T18:00:00Z")
    assert len(panel) == 19
