# Data contract

## Frozen source

- File: `data/raw/official_data_en.csv`
- Upstream commit: `5dcefbb4a4707769980eb4e992f0098fc9584a3f`
- SHA-256: `4e987c08eb865152df91160c97e729f7287f2ba012935e219e4cd3f12dd580d8`
- Required columns: `oblast`, `raion`, `hromada`, `level`, `started_at`, `finished_at`, `source`
- Timestamp interpretation: UTC. Conversion to `Europe/Kyiv` is used only for calendar features.

## Accepted records

1. Remove exact duplicate rows.
2. Parse both timestamps as timezone-aware UTC.
3. Reject missing, unparsable, zero-duration or negative-duration intervals.
4. Primary construction uses only `level in {oblast, raion}`.
5. Exclude `hromada` from the primary target.
6. Exclude `Luhanska oblast` from comparative modeling, pending manual confirmation of the repository convention.

## Oblast state construction

For each oblast, sort all accepted oblast- and raion-level intervals and merge overlapping or touching intervals. The output is a disjoint set of half-open intervals `[start, end)`.

`is_active(t) = 1` when at least one merged oblast interval satisfies `start <= t < end`.

An onset is the start of a merged interval, equivalent to a union-state transition from clear to active.

## Prediction population and target

- Prediction timestamps are hourly UTC timestamps.
- Primary population: timestamps where `is_active(t) = 0`.
- Sensitivity population: all timestamps.
- Horizon: six hours.
- Target: `1` iff at least one union-state onset occurs in `(t, t + 6h]`.
- Timestamps later than `last_observed_onset - 6h` are right-censored and not labeled.

## Historical features

Every historical feature uses events or active duration available at or before `t`:

- hours since latest onset at or before `t`;
- onsets in `(t-24h, t]`;
- onsets in `(t-7d, t]`;
- active minutes in `[t-24h, t)`;
- active minutes in `[t-7d, t)`.

## Evaluation

- Test months: June 2025 through May 2026, one month at a time.
- Training window: preceding 12 months.
- Purge: training timestamps satisfy `t + 6h < test_start`.
- Primary metrics: PR-AUC, ROC-AUC, Brier score and ten-bin expected calibration error.
- PR-AUC and ROC-AUC are undefined when a subgroup contains only one target class.
- Minimum stability flag: at least 30 positives and 30 negatives.

## Reporting-period labels

These are descriptive bins, not proven operational regimes:

- `pre_transition`: before 2025-08-01;
- `transition`: 2025-08-01 through 2025-12-14;
- `post_official_rollout`: from 2025-12-15.

## Prohibited inference

Performance changes cannot be attributed to enemy behavior, threat predictability, reporting delay or operational tactics from these fields alone. The models cannot replace official alert systems.
