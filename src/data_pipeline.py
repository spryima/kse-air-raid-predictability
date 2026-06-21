from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pandas as pd
import yaml

REQUIRED_COLUMNS = {
    "oblast",
    "raion",
    "hromada",
    "level",
    "started_at",
    "finished_at",
    "source",
}


@dataclass(frozen=True)
class DataAuditStats:
    raw_rows: int
    duplicate_excess_rows: int
    unique_rows: int
    invalid_interval_rows: int
    missing_started_at: int
    missing_finished_at: int
    coverage_start_utc: pd.Timestamp
    coverage_end_utc: pd.Timestamp
    sha256: str


def load_config(path: str | Path) -> dict:
    with Path(path).open("r", encoding="utf-8") as file:
        return yaml.safe_load(file)


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_utc(series: pd.Series, name: str) -> pd.Series:
    parsed = pd.to_datetime(series, utc=True, errors="coerce")
    if parsed.isna().any():
        bad = int(parsed.isna().sum())
        raise ValueError(f"{name} contains {bad} unparsable or missing timestamps")
    return parsed


def load_and_clean_alerts(
    csv_path: str | Path,
    expected_sha256: str | None = None,
    included_levels: Iterable[str] = ("oblast", "raion"),
    excluded_oblasts: Iterable[str] = ("Luhanska oblast",),
) -> tuple[pd.DataFrame, DataAuditStats]:
    """Load the frozen CSV and apply only audit-approved cleaning rules.

    Exact duplicate rows are removed. Missing/unparsable timestamps and
    non-positive intervals are rejected. Hromada and excluded oblast filtering
    is explicit through arguments rather than implicit in the parser.
    """
    csv_path = Path(csv_path)
    actual_hash = sha256_file(csv_path)
    if expected_sha256 and actual_hash != expected_sha256:
        raise ValueError(
            f"Dataset SHA-256 mismatch: expected {expected_sha256}, got {actual_hash}"
        )

    raw = pd.read_csv(csv_path)
    missing_columns = REQUIRED_COLUMNS.difference(raw.columns)
    if missing_columns:
        raise ValueError(f"Missing required columns: {sorted(missing_columns)}")

    raw["started_at"] = _parse_utc(raw["started_at"], "started_at")
    raw["finished_at"] = _parse_utc(raw["finished_at"], "finished_at")

    duplicate_excess = int(raw.duplicated().sum())
    unique = raw.drop_duplicates().copy()
    missing_started = int(unique["started_at"].isna().sum())
    missing_finished = int(unique["finished_at"].isna().sum())

    duration = unique["finished_at"] - unique["started_at"]
    invalid_mask = duration <= pd.Timedelta(0)
    invalid_count = int(invalid_mask.sum())
    valid = unique.loc[~invalid_mask].copy()

    allowed_levels = set(included_levels)
    unknown = set(valid["level"].dropna().unique()).difference(
        {"oblast", "raion", "hromada"}
    )
    if unknown:
        raise ValueError(f"Unexpected geographic levels: {sorted(unknown)}")

    model_rows = valid.loc[valid["level"].isin(allowed_levels)].copy()
    model_rows = model_rows.loc[
        ~model_rows["oblast"].isin(set(excluded_oblasts))
    ].copy()
    model_rows.sort_values(["oblast", "started_at", "finished_at"], inplace=True)
    model_rows.reset_index(drop=True, inplace=True)

    stats = DataAuditStats(
        raw_rows=len(raw),
        duplicate_excess_rows=duplicate_excess,
        unique_rows=len(unique),
        invalid_interval_rows=invalid_count,
        missing_started_at=missing_started,
        missing_finished_at=missing_finished,
        coverage_start_utc=valid["started_at"].min(),
        coverage_end_utc=valid["started_at"].max(),
        sha256=actual_hash,
    )
    return model_rows, stats


def merge_intervals(intervals: pd.DataFrame) -> pd.DataFrame:
    """Merge overlapping or touching intervals using [start, end) semantics."""
    if intervals.empty:
        return pd.DataFrame(columns=["started_at", "finished_at"])

    ordered = intervals.sort_values(["started_at", "finished_at"])
    merged: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    current_start: pd.Timestamp | None = None
    current_end: pd.Timestamp | None = None

    for start, end in ordered[["started_at", "finished_at"]].itertuples(index=False):
        if end <= start:
            raise ValueError("merge_intervals received a non-positive interval")
        if current_start is None:
            current_start, current_end = start, end
        elif start <= current_end:
            current_end = max(current_end, end)
        else:
            merged.append((current_start, current_end))
            current_start, current_end = start, end

    if current_start is not None and current_end is not None:
        merged.append((current_start, current_end))

    return pd.DataFrame(merged, columns=["started_at", "finished_at"])


def create_oblast_union_intervals(alerts: pd.DataFrame) -> pd.DataFrame:
    """Collapse oblast and raion records into disjoint oblast-level intervals."""
    required = {"oblast", "started_at", "finished_at"}
    if missing := required.difference(alerts.columns):
        raise ValueError(f"Missing interval columns: {sorted(missing)}")

    pieces: list[pd.DataFrame] = []
    for oblast, group in alerts.groupby("oblast", sort=True):
        merged = merge_intervals(group[["started_at", "finished_at"]])
        merged.insert(0, "oblast", oblast)
        pieces.append(merged)

    if not pieces:
        return pd.DataFrame(columns=["oblast", "started_at", "finished_at"])

    result = pd.concat(pieces, ignore_index=True)
    result.sort_values(["oblast", "started_at"], inplace=True)
    result.reset_index(drop=True, inplace=True)
    return result


def assert_disjoint_union_intervals(union_intervals: pd.DataFrame) -> None:
    for oblast, group in union_intervals.groupby("oblast"):
        ordered = group.sort_values("started_at")
        starts = ordered["started_at"].iloc[1:].reset_index(drop=True)
        previous_ends = ordered["finished_at"].iloc[:-1].reset_index(drop=True)
        if (starts <= previous_ends).any():
            raise AssertionError(f"Union intervals still overlap or touch for {oblast}")
