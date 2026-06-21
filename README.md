# Air-raid alert predictability: auditable baseline

## Research question

How predictable are oblast-level air-raid alert onsets, how does predictability vary geographically, and how robust are simple models under the 2025 evolution from oblast-level to predominantly raion-level reporting?

The analysis evaluates robustness under a reporting and target-construction shift. It does not infer changes in enemy behavior, tactics, or underlying threat predictability.

## Data and reporting-granularity problem

The repository includes a frozen `official_data_en.csv` snapshot at upstream commit `5dcefbb4a4707769980eb4e992f0098fc9584a3f`, verified by SHA-256 in `config.yaml`. The audit found 271,894 source rows, 158,049 rows after exact deduplication, and two non-positive intervals. `hromada` records are excluded from the primary construction; Luhanska oblast is excluded from comparative modeling.

The reporting change was gradual rather than a clean December breakpoint: raion-level records became dominant during August–November 2025, while 15 December 2025 is retained only as the documented official rollout boundary. The labels `pre_transition`, `transition`, and `post_official_rollout` are descriptive bins, not proven operational regimes.

## Target and evaluation population

Accepted `oblast + raion` intervals are merged within each oblast into disjoint half-open `[start, end)` union intervals. An onset is a clear-to-active union-state transition. At hourly timestamp `t`, the target is positive when at least one onset occurs in `(t, t + 6h]`; the final six hours are right-censored.

The primary evaluation population contains only timestamps where the oblast union state is clear at `t`. This restriction was tested rather than assumed. It improves interpretation but selectively excludes active hours and leaves seven oblast-period cells below the configured 30-positive/30-negative stability threshold. The all-timestamps population remains a sensitivity analysis.

## Executed pipeline

1. Validate dataset hash, schema and UTC timestamps.
2. Remove exact duplicates and reject invalid intervals.
3. Build oblast union intervals and the hourly clear-state target panel.
4. Use 12 rolling monthly test folds, June 2025–May 2026, with the preceding 12 months for training and a six-hour purge.
5. Save every out-of-sample prediction, split, metric and calibration bin.
6. Compare two existing models on identical folds:
   - **Seasonal frequency baseline:** smoothed training-only probability hierarchy `oblast × weekday × hour → oblast × hour → oblast → global training prevalence`.
   - **Logistic regression with calendar and own-oblast history features:** oblast, weekday, hour, time since latest onset, onset counts and active minutes over the previous 24 hours and seven days.
7. Run the post-hoc between-versus-within diagnostic using saved predictions only.

## Verified model comparison

| Model | PR-AUC | ROC-AUC | Brier | ECE (10 bins) |
|---|---:|---:|---:|---:|
| Seasonal frequency baseline | 0.7527 | 0.8306 | 0.1523 | 0.0171 |
| Logistic regression with calendar and own-oblast history features | 0.7780 | 0.8421 | 0.1451 | 0.0118 |

The logistic model had higher PR-AUC in 12/12 test months and 19/24 oblasts; lower Brier score in 11/12 months and 20/24 oblasts. This comparison changes both model form and feature set, so it does not isolate the marginal or causal contribution of own-oblast history features.

## Between-versus-within diagnostic

The between-group-only score replaces each saved prediction with the mean prediction in its `oblast × test-month` cell. It preserves between-cell risk stratification while removing within-cell temporal ordering.

| Model | Actual PR / ROC | Between-only PR / ROC | Actual-minus-between PR / ROC |
|---|---:|---:|---:|
| Seasonal frequency baseline | 0.7527 / 0.8306 | 0.7448 / 0.8255 | 0.0079 / 0.0052 |
| Logistic regression with calendar and own-oblast history features | 0.7780 / 0.8421 | 0.7668 / 0.8365 | 0.0113 / 0.0056 |

Across 266 of 288 cells containing both target classes, macro/median within-cell PR-AUC was 0.4677/0.4474 for the seasonal baseline and 0.4792/0.4491 for logistic regression. Macro/median ROC-AUC was 0.5906/0.5794 and 0.5958/0.6007. Actual aggregate PR-AUC and ROC-AUC exceeded the full empirical 95% interval from 200 fixed-seed within-cell permutations for both models.

**The models primarily stratify risk across oblast-month groups. Aggregate within-group temporal discrimination is modest, but exceeds the within-cell permutation reference for both models.**

This is not a variance decomposition; no percentage-explained claim is made. The between-group-only score is post-hoc and not deployable. Aggregate and within-cell summaries use different weighting, PR-AUC depends on prevalence, and the diagnostic does not establish causality.

## Reproduce from a clean checkout

```bash
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

mkdir -p outputs/verification
python -m pytest
python -u -m src.evaluate --config config.yaml --output outputs
python -m src.between_within_diagnostic \
  --baseline-predictions outputs/baseline_oos_predictions.csv.gz \
  --ablation-predictions outputs/ablation_oos_predictions.csv.gz \
  --output-dir outputs/between_within \
  --permutations 200 \
  --seed 20260621
```

`ablation_oos_predictions.csv.gz` and `--ablation-predictions` are retained as technical identifiers for compatibility; user-facing interpretation is a model comparison.

## Limitations and governance

Union aggregation reduces but does not eliminate semantic incomparability across reporting periods. Clear-state filtering is selective. Very long `hromada` alerts remain unresolved and are excluded. The fields do not permit measurement of reporting delays, missed publications, revisions, or causal attribution of performance changes. Some oblast-period and oblast-month cells are sparse or single-class.

The models are research baselines for retrospective analysis only. They are not deployment-ready, must not be used to suppress or delay official warnings, and cannot replace official alert systems.

## Main outputs

- `DATA_AUDIT.md`, `DATA_CONTRACT.md`, `AI_DECISIONS.md`, `REFLECTION.md`
- `outputs/target_population_comparison.csv`, `outputs/target_population_summary.csv`
- `outputs/backtest_splits.csv`
- `outputs/baseline_oos_predictions.csv.gz`, `outputs/ablation_oos_predictions.csv.gz`
- `outputs/seasonal_baseline_metrics.csv`
- `outputs/calendar_plus_own_history_logistic_metrics.csv`
- `outputs/model_comparison.csv`
- `outputs/between_within/`
- `outputs/verification/`
- `FINAL_MANIFEST.md`
