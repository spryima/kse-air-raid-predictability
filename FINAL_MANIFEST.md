# Final manifest

## Canonical source

- Source repository package: `kse_air_raid_predictability_documentation_updated.zip`
- Source package SHA-256: `ae6dad2638e9ecf43a891d61db53b34c915548840fbcb6bae009b1afd3e186ae`
- Canonical repository folder: `kse_air_raid_predictability_FINAL`
- Frozen upstream dataset commit: `5dcefbb4a4707769980eb4e992f0098fc9584a3f`
- Frozen dataset SHA-256: `4e987c08eb865152df91160c97e729f7287f2ba012935e219e4cd3f12dd580d8`
- Verification runtime: Python 3.13.5

Earlier repository ZIP variants and standalone document copies were not used as sources. The diagnostic files already present in the source repository were regenerated during clean verification.

## Verification commands

Executed from the canonical repository root:

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest
.venv/bin/python -u -m src.evaluate --config config.yaml --output outputs
.venv/bin/python -m src.between_within_diagnostic \
  --baseline-predictions outputs/baseline_oos_predictions.csv.gz \
  --ablation-predictions outputs/ablation_oos_predictions.csv.gz \
  --output-dir outputs/between_within \
  --permutations 200 \
  --seed 20260621
```

## Verification status and runtimes

| Step | Result | Wall time |
|---|---|---:|
| Fresh virtual environment creation | passed | 3.31 s |
| Dependency installation | passed | 17.32 s |
| Test suite | **11 passed** | 2.46 s |
| Main evaluation pipeline | passed | 17.21 s |
| Between-versus-within diagnostic | passed | 21.38 s |
| Documentation-to-metrics check | passed | <1 s |

No failure occurred in the final clean verification. Genuine earlier development failures and their corrections are preserved in `AI_DECISIONS.md`, entries 4–8.

## Confirmed run facts

- Raw rows: 271,894
- Rows after exact deduplication: 158,049
- Invalid intervals excluded: 2
- Model-input rows after level and oblast exclusions: 138,780
- Union intervals: 81,952
- Hourly panel rows: 888,072
- OOS predictions per model: 159,255
- Primary target mode: `clear_state_only`

## Confirmed aggregate metrics

| Model | PR-AUC | ROC-AUC | Brier | ECE |
|---|---:|---:|---:|---:|
| Seasonal frequency baseline | 0.752703 | 0.830635 | 0.152269 | 0.017080 |
| Logistic regression with calendar and own-oblast history features | 0.778030 | 0.842087 | 0.145129 | 0.011785 |

## Confirmed between-versus-within metrics

| Model | Between-only PR / ROC | Actual-minus-between PR / ROC | Within-cell macro PR / ROC | Within-cell median PR / ROC |
|---|---:|---:|---:|---:|
| Seasonal frequency baseline | 0.744774 / 0.825477 | 0.007928 / 0.005159 | 0.467732 / 0.590562 | 0.447447 / 0.579362 |
| Logistic regression with calendar and own-oblast history features | 0.766768 / 0.836525 | 0.011262 / 0.005562 | 0.479172 / 0.595807 | 0.449080 / 0.600697 |

Actual aggregate PR-AUC and ROC-AUC exceed the full empirical 95% within-cell permutation interval for both models. The documentation check confirmed that README and `outputs/RESULTS.md` match the generated CSV metrics. This is a diagnostic result, not a variance decomposition or percentage-explained estimate.

## Known unresolved limitations

- The gradual reporting-granularity shift changes the semantics of the oblast union target; aggregation reduces but does not eliminate incomparability.
- Clear-state filtering is selective and leaves seven oblast-period cells below the configured class-count threshold.
- `hromada` records contain unresolved extreme durations and are excluded from the primary target.
- Luhanska oblast is excluded pending manual confirmation of the repository's permanent-alert convention.
- The source fields do not contain publication, ingestion, correction or revision timestamps, so reporting delay and missed-message behavior cannot be measured.
- Donetska oblast contains post-rollout raion records despite the public exception description and requires source-level clarification.
- Performance changes cannot be attributed causally to enemy behavior, tactics or underlying threat predictability.
- The between-group-only score is post-hoc and not deployable; the model comparison does not isolate the marginal contribution of own-oblast history features.
- The models are retrospective analytical baselines and cannot replace official alert systems.

## Files included

- `.gitignore`
- `AI_DECISIONS.md`
- `DATA_AUDIT.md`
- `DATA_CONTRACT.md`
- `FUTURE_WORK.md`
- `README.md`
- `REFLECTION.md`
- `config.yaml`
- `data/raw/official_data_en.csv`
- `outputs/RESULTS.md`
- `outputs/ablation_oos_predictions.csv.gz`
- `outputs/backtest_splits.csv`
- `outputs/baseline_oos_predictions.csv.gz`
- `outputs/between_within/BETWEEN_WITHIN_DIAGNOSTIC.md`
- `outputs/between_within/between_within_manifest.json`
- `outputs/between_within/between_within_summary.csv`
- `outputs/between_within/within_cell_permutations.csv.gz`
- `outputs/between_within/within_oblast_month_metrics.csv`
- `outputs/calendar_plus_own_history_logistic_metrics.csv`
- `outputs/calendar_plus_own_history_logistic_reliability_bins.csv`
- `outputs/model_comparison.csv`
- `outputs/oblast_union_intervals.csv.gz`
- `outputs/run_manifest.json`
- `outputs/seasonal_baseline_metrics.csv`
- `outputs/seasonal_baseline_reliability_bins.csv`
- `outputs/target_population_comparison.csv`
- `outputs/target_population_summary.csv`
- `outputs/verification/diagnostic.log`
- `outputs/verification/diagnostic_seconds.txt`
- `outputs/verification/documentation_check.json`
- `outputs/verification/evaluate.log`
- `outputs/verification/evaluate_seconds.txt`
- `outputs/verification/pip_freeze.txt`
- `outputs/verification/pip_install.log`
- `outputs/verification/pip_install_seconds.txt`
- `outputs/verification/pytest.log`
- `outputs/verification/pytest_seconds.txt`
- `outputs/verification/python_version.txt`
- `outputs/verification/venv_create_seconds.txt`
- `pytest.ini`
- `requirements.txt`
- `src/__init__.py`
- `src/__main__.py`
- `src/ablation.py`
- `src/baseline.py`
- `src/between_within_diagnostic.py`
- `src/data_pipeline.py`
- `src/evaluate.py`
- `src/targets.py`
- `tests/conftest.py`
- `tests/test_baseline_and_splits.py`
- `tests/test_data_pipeline.py`
- `tests/test_targets.py`
- `FINAL_MANIFEST.md`
