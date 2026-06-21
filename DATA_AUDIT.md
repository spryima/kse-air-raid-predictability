# Data audit and target-construction validation

## Decision

Do not model the raw target “any oblast/raion record starts in the next six
hours”. After the reporting-granularity change, one operational alert can
generate several district records and staggered district starts.

The defensible primary target is an **oblast any-alert state onset**:

1. remove exact duplicate rows;
2. exclude invalid intervals;
3. use `oblast` and `raion` records;
4. merge overlapping intervals within each oblast into `[start, end)` union
   intervals;
5. define an onset only when the oblast union state changes from clear to
   at least one active alert;
6. at hourly timestamp `t`, set `y=1` if an onset occurs in `(t, t+6h]`.

Keep the raw “any district record starts” target only as a sensitivity check.

## 1. Verified dataset facts

- Snapshot commit: `5dcefbb4a4707769980eb4e992f0098fc9584a3f`
- SHA-256: `4e987c08eb865152df91160c97e729f7287f2ba012935e219e4cd3f12dd580d8`
- Schema: `oblast, raion, hromada, level, started_at, finished_at, source`
- Raw rows: 271,894
- Unique rows after exact deduplication: 158,049
- Coverage: 2022-03-15 16:10:34+00:00 to 2026-06-21 00:41:37+00:00
- All timestamps parse as UTC; the repository documentation also states UTC.
- Missing `started_at`: 0
- Missing `finished_at`: 0
- Levels after deduplication:
  - oblast: 65,128
  - raion: 73,655
  - hromada: 19,266
- Exact duplicate excess rows: 113,845
- Rows belonging to duplicate groups: 227,690
- Non-positive-duration rows: 2

## 2. Reporting-methodology breakpoint

The data do not support one clean December breakpoint.

- Raion records become the majority on a sustained 14-day basis from
  2025-08-14 00:00:00+00:00.
- They exceed 70% from 2025-09-07 00:00:00+00:00.
- They exceed 90% from 2025-11-17 00:00:00+00:00.
- The external official rollout date is 2025-12-15, but the empirical
  transition starts months earlier.

Use three regimes:

- pre-transition: through 2025-07-31;
- transition: 2025-08-01 through 2025-12-14;
- post-official rollout: from 2025-12-15.

Treat alternative empirical cutoffs as sensitivity analyses.

## 3. Data-quality risks

- Exact duplicates would almost double many event counts if not removed.
- Two zero-duration raion records must be rejected.
- Hromada records contain multi-day and multi-month alerts, including a maximum
  of 604.1 days.
  Their semantics differ and they should not enter the primary oblast target.
- There are no overlaps within the same geographic unit after deduplication,
  but extensive overlaps across raions and levels within an oblast are expected.
- The final snapshot is right-censored; prediction timestamps later than six
  hours before the last reliable observation cannot be labeled.
- Luhanska oblast is not comparable: the repository documents a permanent alert
  that is omitted from the CSV.
- The dataset has no message ID, publication timestamp, ingestion timestamp,
  revision flag or imputation flag for the official records.

## 4. Target comparability result

Mean six-hour positive rate across oblasts:

| period            |   mean_raw_target |   median_raw_target |   mean_union_target |   median_union_target |   mean_aggregation_gap_pp |   max_aggregation_gap_pp |
|:------------------|------------------:|--------------------:|--------------------:|----------------------:|--------------------------:|-------------------------:|
| post_official     |             0.467 |               0.497 |               0.415 |                 0.489 |                     5.250 |                   40.044 |
| pre_stable_2025H1 |             0.395 |               0.407 |               0.393 |                 0.407 |                     0.271 |                    3.011 |
| transition        |             0.424 |               0.448 |               0.384 |                 0.432 |                     3.965 |                   24.340 |

Before the transition, the mean difference between the raw-record target and
the union-onset target is only about
0.3
percentage points. Post-rollout it rises to
5.2
points, with a maximum oblast-level distortion of
40.0
points.

Therefore raw district starts are not comparable across regimes. Union onsets
substantially reduce the mechanical reporting effect, but do not eliminate it:
pre-transition “oblast active” usually meant an oblast-wide alert, whereas
post-transition “oblast active” may mean only one raion is active.

## 5. Unresolved questions

- Whether identical simultaneous raion rows represent one oblast-wide alert
  expanded across districts is strongly suggested by the data but not explicitly
  documented in the CSV.
- Whether very long hromada alerts are genuine persistent local alerts,
  operational conventions or parser artifacts cannot be determined.
- Reporting delay, missed Telegram messages, corrections and retrospective
  revisions cannot be measured without publication/ingestion identifiers.
- Operational threat changes and reporting-methodology changes cannot be
  causally separated using alert intervals alone.
- Donetska oblast contains post-2025-12-15 raion records despite the public
  rollout announcement describing Donetsk and Luhansk as exceptions; this
  requires source-level clarification.

## 6. Minimal implementation sequence

1. Freeze the dataset commit, hash and configuration.
2. Parse UTC timestamps; assert schema and allowed levels.
3. Remove exact duplicates; reject missing or non-positive intervals.
4. Produce monthly and rolling level-share diagnostics.
5. Keep `hromada` separate; exclude Luhanska oblast from comparative modeling.
6. Replay `oblast + raion` intervals and form the oblast union state.
7. Generate hourly union-onset targets with the last six hours censored.
8. Save raw-target and union-target prevalence by oblast and regime.
9. Add tests for duplicates, interval ordering, right censoring and
   `(t, t+6h]` boundary behavior.
10. Stop and review the audit before creating any predictive features.

---

## Addendum: clear-state evaluation population

The proposed restriction to oblast-hours where the union alert state is clear at prediction time was tested rather than assumed.

| Reporting-period label | Total oblast-hours | Clear eligible | Active hours excluded | Excluded | All-timestamp prevalence | Clear-state prevalence | Median hours from clear timestamp to next observed onset | Usable oblast-period cells |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| pre_transition | 701,568 | 619,416 | 82,152 | 11.71% | 36.99% | 34.94% | 11.41 | 24/24 |
| transition | 78,336 | 60,730 | 17,606 | 22.47% | 38.42% | 33.35% | 13.64 | 21/24 |
| post_official_rollout | 108,168 | 78,542 | 29,626 | 27.39% | 41.57% | 34.54% | 14.39 | 20/24 |

**Observed result.** The restriction improves operational interpretation because it asks whether a new alert state will begin when no alert is currently active. Aggregate sample size and both classes remain sufficient.

**Limitation.** The restriction is selective rather than neutral. Seven oblast-period cells fail the configured threshold of 30 positives and 30 negatives. In several eastern oblasts, most hours are already active and the remaining clear hours are followed rapidly by another onset, producing near-all-positive eligible samples. This limits geographic comparability and makes subgroup metrics unstable or undefined.

**Decision.** Use clear-state-only as the primary evaluation population, retain all-timestamps target statistics as a sensitivity analysis, and explicitly flag inadequate oblast-period cells. This does not remove the semantic reporting shift identified in the original audit.
