# AI decisions and validation log

## 1. Use a clear-state-only primary population

- **Proposal:** Evaluate only oblast-hours where the union alert state is clear at prediction time.
- **Risk:** Severe sample loss, selection bias, and near-single-class samples in high-alert oblasts.
- **Validation performed:** Compared all timestamps and clear-state timestamps by oblast and reporting period, including exclusions, positive/negative counts, prevalence and time to next onset.
- **Result:** Aggregate sample remains usable, but 7 oblast-period cells fail the 30-positive/30-negative threshold. Post-rollout active-state exclusions reach 27.4% overall and exceed 74% in several eastern oblasts.
- **Adjustment:** Use clear-state-only as primary for operational interpretability; preserve all-timestamps comparison and flag unstable cells rather than suppressing them.

## 2. Aggregate district records through interval union

- **Proposal:** Merge overlapping `oblast + raion` intervals within each oblast and define onset as a `0→1` union-state transition.
- **Risk:** Counting district starts would mechanically inflate the target after reporting granularity changed; union aggregation still changes semantics from oblast-wide to any-raion-active.
- **Validation performed:** Compared raw-record and union-onset six-hour targets across pre/transition/post periods.
- **Result:** Mean raw-versus-union distortion increased materially after the granularity shift.
- **Adjustment:** Union onset is primary; semantic incomparability remains an explicit limitation.

## 3. Seasonal probability hierarchy

- **Proposal:** Estimate training-only probabilities using oblast × weekday × hour, then fall back to oblast × hour, oblast, and global prevalence.
- **Risk:** Sparse cells and overconfident empirical rates.
- **Validation performed:** Required at least 30 observations per selected cell and applied alpha=20 parent-level smoothing.
- **Result:** 93.76% of OOS predictions used the finest cell, 6.21% used oblast × hour, and 0.03% used oblast. No global fallback was required in the executed folds.
- **Adjustment:** Retain the documented hierarchy and save the fallback used for every prediction.

## 4. First test failure: local package imports

- **Proposal:** Run tests directly with `pytest`.
- **Risk:** Repository root was not on `sys.path` in the execution environment.
- **Validation performed:** Initial collection failed with `ModuleNotFoundError: No module named 'src.*'` for all three test modules.
- **Result:** No tests executed.
- **Adjustment:** Added `tests/conftest.py` to insert the repository root. Subsequent suite passed.

## 5. First logistic-model implementation

- **Proposal:** Fit `LogisticRegression(solver='lbfgs')` on expanding training windows.
- **Risk:** Runtime incompatible with the deadline and clean reproducibility.
- **Validation performed:** Execution completed only 8 of 12 folds before the 300-second limit.
- **Result:** Failed the timebox gate.
- **Adjustment:** Switched to L2-regularized stochastic logistic regression (`SGDClassifier(loss='log_loss')`) with fixed seed; model family and features remained unchanged.

## 6. Expanding versus rolling training data

- **Proposal:** Use all earlier observations in each fold.
- **Risk:** Repeatedly transforming 600–700k rows made the clean run unnecessarily expensive and gave old reporting conventions growing influence.
- **Validation performed:** The SGD version still timed out after 9 folds under expanding windows.
- **Result:** Failed reproducibility/runtime gate.
- **Adjustment:** Adopted a documented rolling 12-month training window with the same six-hour purge. This is also better aligned with robustness under reporting evolution.

## 7. Full-run serialization failure

- **Proposal:** Save the complete 888,072-row hourly panel as compressed CSV during every run.
- **Risk:** It is derivable, not required for auditability, and gzip serialization caused runtime instability.
- **Validation performed:** Multiple CLI runs exceeded 120–180 seconds and were killed during panel serialization; a partial 4 MB file confirmed the location.
- **Result:** Clean run was not reproducible within the execution limit.
- **Adjustment:** Do not serialize the derived panel by default. Save frozen input, union intervals, splits, OOS predictions, metrics and configuration. Clean run then completed in 28.75 seconds.

## 8. Memory-cleanup regression

- **Proposal:** Delete source tables before model fitting to reduce memory pressure.
- **Risk:** Later manifest code still referenced deleted variables.
- **Validation performed:** Clean run failed with `UnboundLocalError: cannot access local variable 'alerts'` after all model folds completed.
- **Result:** Pipeline failure at final manifest creation.
- **Adjustment:** Store row counts before releasing the tables. Final clean run completed successfully.

## 9. Correct interpretation of the model comparison and between-versus-within diagnostic

- **Proposal:** Treat the second model comparison as if it isolated the added contribution of own-oblast history features.
- **Risk:** The comparison changes both model form and feature set, so it does not isolate the marginal or causal contribution of own-history features. Aggregate discrimination may also be dominated by persistent differences across `oblast × test-month` groups rather than timing discrimination within those groups.
- **Validation performed:** Reframed the result as a model comparison and evaluated the existing saved out-of-sample predictions using a between-group-only score, within-cell metrics, and 200 fixed-seed permutations within each `oblast × test-month` cell. No model was refit and no backtest logic was changed.
- **Result:** Between-group-only scores remain close to actual aggregate scores, while actual PR-AUC and ROC-AUC exceed the within-cell permutation reference for both models. Within-cell discrimination is positive but modest. This is a diagnostic comparison of nonlinear ranking metrics, not a variance decomposition, and it supports no percentage-explained claim.
- **Adjustment:** Use the terminology “model comparison: seasonal frequency baseline versus logistic regression with calendar and own-oblast history features.” State the corrected conclusion: “The models primarily stratify risk across oblast-month groups. Aggregate within-group temporal discrimination is modest, but exceeds the within-cell permutation reference for both models.” Explicitly state that the between-group-only score is post-hoc and not deployable and that the model comparison does not isolate the marginal causal contribution of own-history features.
