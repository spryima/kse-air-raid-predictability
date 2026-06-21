# Verified executed results

These results were regenerated from the frozen dataset in a fresh virtual environment. Both models use the same 12 purged rolling monthly test folds and the same clear-state-only OOS population.

## Evaluation population

| Reporting-period label | Total oblast-hours | Clear-state eligible | Active hours excluded | All-timestamp prevalence | Clear-state prevalence | Clear positives / negatives | Median time to next onset | Usable oblast-period cells |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `pre_transition` | 701,568 | 619,416 | 11.71% | 0.3699 | 0.3494 | 216,435 / 402,981 | 11.41 h | 24/24 |
| `transition` | 78,336 | 60,730 | 22.47% | 0.3842 | 0.3335 | 20,254 / 40,476 | 13.64 h | 21/24 |
| `post_official_rollout` | 108,168 | 78,542 | 27.39% | 0.4157 | 0.3454 | 27,130 / 51,412 | 14.39 h | 20/24 |

The clear-state population is statistically usable in aggregate, but seven oblast-period cells fail the configured minimum of 30 positives and 30 negatives. The restriction improves operational interpretation by asking about a new onset only when the oblast is currently clear, but it is selective: exclusion rises from 11.71% pre-transition to 27.39% post-official-rollout and changes class balance.

## Aggregate model comparison

Out-of-sample observations per model: **159,255**; positives: **55,401**; negatives: **103,854**; prevalence: **0.3479**.

| Model | PR-AUC | ROC-AUC | Brier | ECE (10 bins) | Mean predicted probability |
|---|---:|---:|---:|---:|---:|
| Seasonal frequency baseline | 0.752703 | 0.830635 | 0.152269 | 0.017080 | 0.330796 |
| Logistic regression with calendar and own-oblast history features | 0.778030 | 0.842087 | 0.145129 | 0.011785 | 0.340598 |

The fold-specific constant training-prevalence reference produced PR-AUC 0.354582, ROC-AUC 0.506640, and Brier 0.227033 when its OOS predictions were pooled.

### Stability of model differences

| Comparison criterion | Test months | Oblasts |
|---|---:|---:|
| Logistic PR-AUC higher | 12/12 | 19/24 |
| Logistic ROC-AUC higher | 9/12 | 16/24 |
| Logistic Brier lower | 11/12 | 20/24 |

This is a model comparison, not a feature-isolation experiment. Model form and feature set change together; the result does not isolate the marginal or causal contribution of own-oblast history features.

## Between-versus-within predictability diagnostic

The between-group-only score replaces each prediction with the mean score for its `oblast × test-month` cell. It is a post-hoc diagnostic that preserves between-cell stratification and removes within-cell temporal ordering.

| Model | Actual PR-AUC | Actual ROC-AUC | Between-only PR-AUC | Between-only ROC-AUC | Actual-minus-between PR gap | Actual-minus-between ROC gap |
|---|---:|---:|---:|---:|---:|---:|
| Seasonal frequency baseline | 0.752703 | 0.830635 | 0.744774 | 0.825477 | 0.007928 | 0.005159 |
| Logistic regression with calendar and own-oblast history features | 0.778030 | 0.842087 | 0.766768 | 0.836525 | 0.011262 | 0.005562 |

### Within-cell metrics

Metrics are calculated separately in the 266 of 288 `oblast × test-month` cells containing both target classes, then summarized with equal cell weight.

| Model | Macro PR-AUC | Median PR-AUC | Macro ROC-AUC | Median ROC-AUC |
|---|---:|---:|---:|---:|
| Seasonal frequency baseline | 0.467732 | 0.447447 | 0.590562 | 0.579362 |
| Logistic regression with calendar and own-oblast history features | 0.479172 | 0.449080 | 0.595807 | 0.600697 |

### Within-cell permutation reference

| Model | PR-AUC mean [95% interval] | ROC-AUC mean [95% interval] |
|---|---:|---:|
| Seasonal frequency baseline | 0.718744 [0.717298, 0.720405] | 0.809306 [0.808446, 0.810101] |
| Logistic regression with calendar and own-oblast history features | 0.746616 [0.745434, 0.747958] | 0.822819 [0.822003, 0.823494] |

Actual aggregate PR-AUC and ROC-AUC exceed the full empirical 95% within-cell permutation interval for both models. This statement is aggregate; it does not claim that every individual oblast-month cell outperformed a cell-specific reference.

**The models primarily stratify risk across oblast-month groups. Aggregate within-group temporal discrimination is modest, but exceeds the within-cell permutation reference for both models.**

## Interpretation limits

- This is not a variance decomposition.
- No percentage-explained claim is made.
- The between-group-only score is post-hoc and not deployable because its cell mean uses all saved predictions in the test month.
- Aggregate metrics weight observations; macro and median within-cell metrics weight valid cells equally.
- PR-AUC depends on class prevalence, which varies across cells.
- The model comparison does not isolate the marginal or causal contribution of own-oblast history features.
- Reporting-granularity evolution, target semantics, and operational threat changes cannot be causally separated from these fields.

## Governance

These models are retrospective analytical baselines only. They are not operationally deployment-ready and cannot replace official alert systems.
