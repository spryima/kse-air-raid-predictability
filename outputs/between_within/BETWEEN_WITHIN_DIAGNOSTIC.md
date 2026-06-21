# Between-versus-within predictability diagnostic

This diagnostic uses the existing saved out-of-sample predictions. No model was
refit, no feature was added and no backtest window was changed.

## Aggregate, between-group-only and within-cell permutation results

| model                              |   actual_pr_auc |   between_group_only_pr_auc |   actual_minus_between_pr_auc |   permuted_pr_auc_mean |   permuted_pr_auc_p2_5 |   permuted_pr_auc_p97_5 |   actual_roc_auc |   between_group_only_roc_auc |   actual_minus_between_roc_auc |   permuted_roc_auc_mean |   permuted_roc_auc_p2_5 |   permuted_roc_auc_p97_5 |
|:-----------------------------------|----------------:|----------------------------:|------------------------------:|-----------------------:|-----------------------:|------------------------:|-----------------:|-----------------------------:|-------------------------------:|------------------------:|------------------------:|-------------------------:|
| seasonal_baseline                  |        0.752703 |                    0.744774 |                      0.007928 |               0.718744 |               0.717298 |                0.720405 |         0.830635 |                     0.825477 |                       0.005159 |                0.809306 |                0.808446 |                 0.810101 |
| calendar_plus_own_history_logistic |        0.778030 |                    0.766768 |                      0.011262 |               0.746616 |               0.745434 |                0.747958 |         0.842087 |                     0.836525 |                       0.005562 |                0.822819 |                0.822003 |                 0.823494 |

The between-group-only score replaces each prediction with the mean prediction
for its `oblast × test_month` cell. The diagnostic gap is actual performance
minus this between-group-only performance.

The permutation reference uses 200 fixed-seed permutations within
each `oblast × test_month` cell (seed `20260621`). Reported intervals are empirical
2.5th and 97.5th percentiles.

## Within-cell discrimination

Here “cell” means `oblast × test_month`, matching the permutation strata.
Metrics are calculated separately in each cell and summarized with equal cell
weight. Cells without both target classes are excluded.

| model                              |   oblast_month_cells_total |   oblast_month_cells_with_both_classes |   within_cell_pr_auc_macro |   within_cell_pr_auc_median |   within_cell_roc_auc_macro |   within_cell_roc_auc_median |
|:-----------------------------------|---------------------------:|---------------------------------------:|---------------------------:|----------------------------:|----------------------------:|-----------------------------:|
| seasonal_baseline                  |                        288 |                                    266 |                   0.467732 |                    0.447447 |                    0.590562 |                     0.579362 |
| calendar_plus_own_history_logistic |                        288 |                                    266 |                   0.479172 |                    0.449080 |                    0.595807 |                     0.600697 |

## Interpretation limits

- These are diagnostic comparisons of nonlinear ranking metrics, not a variance
  decomposition and not a percentage explained.
- Aggregate metrics weight observations, while macro and median within-cell
  metrics weight valid oblast-month cells equally.
- PR-AUC depends on class prevalence, which differs across cells.
- The between-group-only score is post-hoc: its cell mean is calculated from all
  saved predictions in the test month. It is not presented as a deployable
  real-time predictor.
- Within-cell permutations preserve cell membership and each model's score
  distribution but destroy score-target ordering inside cells. They do not
  establish causality or identify why timing discrimination exists.
- One-class cells are retained in aggregate diagnostics but omitted from
  cell-level PR-AUC and ROC-AUC summaries.

## Exact reproduction command

```bash
python -m src.between_within_diagnostic --baseline-predictions outputs/baseline_oos_predictions.csv.gz --ablation-predictions outputs/ablation_oos_predictions.csv.gz --output-dir outputs/between_within --permutations 200 --seed 20260621
```
