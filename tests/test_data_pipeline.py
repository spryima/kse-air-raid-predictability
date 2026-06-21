from pathlib import Path

import pandas as pd

from src.data_pipeline import (
    create_oblast_union_intervals,
    load_and_clean_alerts,
    merge_intervals,
    sha256_file,
)


def test_exact_duplicate_removal_and_invalid_interval_rejection(tmp_path: Path):
    rows = [
        {
            "oblast": "Test oblast",
            "raion": None,
            "hromada": None,
            "level": "oblast",
            "started_at": "2025-01-01T00:00:00Z",
            "finished_at": "2025-01-01T01:00:00Z",
            "source": "x",
        },
        {
            "oblast": "Test oblast",
            "raion": None,
            "hromada": None,
            "level": "oblast",
            "started_at": "2025-01-01T00:00:00Z",
            "finished_at": "2025-01-01T01:00:00Z",
            "source": "x",
        },
        {
            "oblast": "Test oblast",
            "raion": "Test raion",
            "hromada": None,
            "level": "raion",
            "started_at": "2025-01-02T00:00:00Z",
            "finished_at": "2025-01-02T00:00:00Z",
            "source": "x",
        },
    ]
    path = tmp_path / "alerts.csv"
    pd.DataFrame(rows).to_csv(path, index=False)

    cleaned, stats = load_and_clean_alerts(
        path,
        expected_sha256=sha256_file(path),
        included_levels=["oblast", "raion"],
        excluded_oblasts=[],
    )
    assert stats.raw_rows == 3
    assert stats.duplicate_excess_rows == 1
    assert stats.unique_rows == 2
    assert stats.invalid_interval_rows == 1
    assert len(cleaned) == 1


def test_interval_union_merges_overlaps_and_touching_intervals():
    frame = pd.DataFrame(
        {
            "started_at": pd.to_datetime(
                [
                    "2025-01-01T00:00:00Z",
                    "2025-01-01T00:30:00Z",
                    "2025-01-01T02:00:00Z",
                    "2025-01-01T03:00:00Z",
                ],
                utc=True,
            ),
            "finished_at": pd.to_datetime(
                [
                    "2025-01-01T01:00:00Z",
                    "2025-01-01T02:00:00Z",
                    "2025-01-01T03:00:00Z",
                    "2025-01-01T04:00:00Z",
                ],
                utc=True,
            ),
        }
    )
    merged = merge_intervals(frame)
    assert len(merged) == 1
    assert merged.iloc[0]["started_at"] == pd.Timestamp("2025-01-01T00:00:00Z")
    assert merged.iloc[0]["finished_at"] == pd.Timestamp("2025-01-01T04:00:00Z")


def test_union_is_computed_separately_by_oblast():
    frame = pd.DataFrame(
        {
            "oblast": ["A", "A", "B"],
            "started_at": pd.to_datetime(
                [
                    "2025-01-01T00:00:00Z",
                    "2025-01-01T00:30:00Z",
                    "2025-01-01T00:15:00Z",
                ],
                utc=True,
            ),
            "finished_at": pd.to_datetime(
                [
                    "2025-01-01T01:00:00Z",
                    "2025-01-01T02:00:00Z",
                    "2025-01-01T00:45:00Z",
                ],
                utc=True,
            ),
        }
    )
    result = create_oblast_union_intervals(frame)
    assert len(result) == 2
    assert set(result["oblast"]) == {"A", "B"}
