"""Between-versus-within predictability diagnostic from saved OOS predictions.

This module does not refit any model or modify the existing backtest. It compares
actual aggregate ranking performance with two post-hoc diagnostics:

1. a between-group-only score equal to the mean prediction in each
   oblast x test-month cell; and
2. fixed-seed permutations of predictions within those same cells.

The metrics are nonlinear ranking metrics. Results are diagnostic gaps, not a
variance decomposition and not a percentage explained.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

KEY_COLUMNS = [
    "timestamp",
    "oblast",
    "reporting_period",
    "actual_target",
    "test_month",
]
GROUP_COLUMNS = ["oblast", "test_month"]
REQUIRED_COLUMNS = KEY_COLUMNS + ["predicted_probability", "model"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--baseline-predictions",
        type=Path,
        required=True,
    )
    parser.add_argument(
        "--ablation-predictions",
        type=Path,
        required=True,
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--permutations", type=int, default=200)
    parser.add_argument("--seed", type=int, default=20260621)
    return parser.parse_args()


def load_predictions(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    missing = sorted(set(REQUIRED_COLUMNS) - set(df.columns))
    if missing:
        raise ValueError(f"{path} is missing required columns: {missing}")

    df = df[REQUIRED_COLUMNS].copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, errors="raise")
    df["actual_target"] = pd.to_numeric(df["actual_target"], errors="raise").astype(int)
    df["predicted_probability"] = pd.to_numeric(
        df["predicted_probability"], errors="raise"
    ).astype(float)

    if not set(df["actual_target"].unique()).issubset({0, 1}):
        raise ValueError(f"{path} contains non-binary targets")
    if not np.isfinite(df["predicted_probability"]).all():
        raise ValueError(f"{path} contains non-finite predictions")
    if not df["predicted_probability"].between(0, 1).all():
        raise ValueError(f"{path} contains probabilities outside [0, 1]")
    if df.duplicated(KEY_COLUMNS).any():
        raise ValueError(f"{path} contains duplicate OOS keys")

    return df.sort_values(KEY_COLUMNS, kind="stable").reset_index(drop=True)


def validate_same_population(frames: Iterable[pd.DataFrame]) -> None:
    frames = list(frames)
    reference = frames[0][KEY_COLUMNS]
    for index, frame in enumerate(frames[1:], start=1):
        if len(frame) != len(reference):
            raise ValueError(
                f"Prediction population length differs: {len(reference)} vs {len(frame)}"
            )
        if not reference.equals(frame[KEY_COLUMNS]):
            raise ValueError(f"Prediction population differs for frame {index}")


def ranking_metrics(y_true: np.ndarray, score: np.ndarray) -> tuple[float, float]:
    if np.unique(y_true).size < 2:
        return np.nan, np.nan
    return (
        float(average_precision_score(y_true, score)),
        float(roc_auc_score(y_true, score)),
    )


def between_group_scores(df: pd.DataFrame) -> np.ndarray:
    return (
        df.groupby(GROUP_COLUMNS, sort=False)["predicted_probability"]
        .transform("mean")
        .to_numpy(dtype=float)
    )


def group_indices(df: pd.DataFrame) -> list[np.ndarray]:
    return [
        np.asarray(index_values, dtype=np.int64)
        for index_values in df.groupby(GROUP_COLUMNS, sort=True).indices.values()
    ]


def within_cell_metrics(df: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for (oblast, test_month), group in df.groupby(GROUP_COLUMNS, sort=True):
        y = group["actual_target"].to_numpy(dtype=int)
        score = group["predicted_probability"].to_numpy(dtype=float)
        valid = np.unique(y).size == 2
        pr_auc, roc_auc = ranking_metrics(y, score) if valid else (np.nan, np.nan)
        rows.append(
            {
                "model": group["model"].iloc[0],
                "oblast": oblast,
                "test_month": test_month,
                "n_observations": len(group),
                "positive_count": int(y.sum()),
                "negative_count": int(len(y) - y.sum()),
                "prevalence": float(y.mean()),
                "has_both_classes": bool(valid),
                "pr_auc": pr_auc,
                "roc_auc": roc_auc,
            }
        )
    return pd.DataFrame(rows)


def permutation_diagnostic(
    frames: dict[str, pd.DataFrame],
    groups: list[np.ndarray],
    n_permutations: int,
    seed: int,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    model_scores = {
        name: frame["predicted_probability"].to_numpy(dtype=float)
        for name, frame in frames.items()
    }
    y = next(iter(frames.values()))["actual_target"].to_numpy(dtype=int)
    rows: list[dict[str, object]] = []

    for permutation_id in range(n_permutations):
        # One common index permutation is applied to both model score vectors,
        # making the two null diagnostics paired and exactly reproducible.
        permuted_source_index = np.arange(len(y), dtype=np.int64)
        for idx in groups:
            permuted_source_index[idx] = rng.permutation(idx)

        for name, scores in model_scores.items():
            permuted_scores = scores[permuted_source_index]
            pr_auc, roc_auc = ranking_metrics(y, permuted_scores)
            rows.append(
                {
                    "permutation_id": permutation_id,
                    "model": name,
                    "pr_auc": pr_auc,
                    "roc_auc": roc_auc,
                }
            )

    return pd.DataFrame(rows)


def summarize(
    frames: dict[str, pd.DataFrame],
    cell_metrics: pd.DataFrame,
    permutation_metrics: pd.DataFrame,
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []

    for name, frame in frames.items():
        y = frame["actual_target"].to_numpy(dtype=int)
        actual_score = frame["predicted_probability"].to_numpy(dtype=float)
        between_score = between_group_scores(frame)
        actual_pr, actual_roc = ranking_metrics(y, actual_score)
        between_pr, between_roc = ranking_metrics(y, between_score)

        valid_cells = cell_metrics[
            (cell_metrics["model"] == name) & cell_metrics["has_both_classes"]
        ]
        model_perm = permutation_metrics[permutation_metrics["model"] == name]

        rows.append(
            {
                "model": name,
                "n_oos_predictions": len(frame),
                "positive_count": int(y.sum()),
                "negative_count": int(len(y) - y.sum()),
                "prevalence": float(y.mean()),
                "oblast_month_cells_total": int(
                    frame.groupby(GROUP_COLUMNS, sort=False).ngroups
                ),
                "oblast_month_cells_with_both_classes": len(valid_cells),
                "actual_pr_auc": actual_pr,
                "actual_roc_auc": actual_roc,
                "between_group_only_pr_auc": between_pr,
                "between_group_only_roc_auc": between_roc,
                "actual_minus_between_pr_auc": actual_pr - between_pr,
                "actual_minus_between_roc_auc": actual_roc - between_roc,
                "permuted_pr_auc_mean": float(model_perm["pr_auc"].mean()),
                "permuted_pr_auc_p2_5": float(model_perm["pr_auc"].quantile(0.025)),
                "permuted_pr_auc_p97_5": float(model_perm["pr_auc"].quantile(0.975)),
                "permuted_roc_auc_mean": float(model_perm["roc_auc"].mean()),
                "permuted_roc_auc_p2_5": float(model_perm["roc_auc"].quantile(0.025)),
                "permuted_roc_auc_p97_5": float(model_perm["roc_auc"].quantile(0.975)),
                "within_cell_pr_auc_macro": float(valid_cells["pr_auc"].mean()),
                "within_cell_pr_auc_median": float(valid_cells["pr_auc"].median()),
                "within_cell_roc_auc_macro": float(valid_cells["roc_auc"].mean()),
                "within_cell_roc_auc_median": float(valid_cells["roc_auc"].median()),
            }
        )

    return pd.DataFrame(rows)


def make_markdown_report(
    summary: pd.DataFrame,
    n_permutations: int,
    seed: int,
    command: str,
) -> str:
    display = summary[
        [
            "model",
            "actual_pr_auc",
            "between_group_only_pr_auc",
            "actual_minus_between_pr_auc",
            "permuted_pr_auc_mean",
            "permuted_pr_auc_p2_5",
            "permuted_pr_auc_p97_5",
            "actual_roc_auc",
            "between_group_only_roc_auc",
            "actual_minus_between_roc_auc",
            "permuted_roc_auc_mean",
            "permuted_roc_auc_p2_5",
            "permuted_roc_auc_p97_5",
        ]
    ].copy()

    within = summary[
        [
            "model",
            "oblast_month_cells_total",
            "oblast_month_cells_with_both_classes",
            "within_cell_pr_auc_macro",
            "within_cell_pr_auc_median",
            "within_cell_roc_auc_macro",
            "within_cell_roc_auc_median",
        ]
    ].copy()

    return f"""# Between-versus-within predictability diagnostic

This diagnostic uses the existing saved out-of-sample predictions. No model was
refit, no feature was added and no backtest window was changed.

## Aggregate, between-group-only and within-cell permutation results

{display.to_markdown(index=False, floatfmt='.6f')}

The between-group-only score replaces each prediction with the mean prediction
for its `oblast × test_month` cell. The diagnostic gap is actual performance
minus this between-group-only performance.

The permutation reference uses {n_permutations} fixed-seed permutations within
each `oblast × test_month` cell (seed `{seed}`). Reported intervals are empirical
2.5th and 97.5th percentiles.

## Within-cell discrimination

Here “cell” means `oblast × test_month`, matching the permutation strata.
Metrics are calculated separately in each cell and summarized with equal cell
weight. Cells without both target classes are excluded.

{within.to_markdown(index=False, floatfmt='.6f')}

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
{command}
```
"""


def main() -> None:
    args = parse_args()
    if args.permutations <= 0:
        raise ValueError("--permutations must be positive")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    baseline = load_predictions(args.baseline_predictions)
    ablation = load_predictions(args.ablation_predictions)
    validate_same_population([baseline, ablation])

    frames = {
        str(baseline["model"].iloc[0]): baseline,
        str(ablation["model"].iloc[0]): ablation,
    }
    groups = group_indices(baseline)

    cell_metrics = pd.concat(
        [within_cell_metrics(frame) for frame in frames.values()],
        ignore_index=True,
    )
    permutation_metrics = permutation_diagnostic(
        frames=frames,
        groups=groups,
        n_permutations=args.permutations,
        seed=args.seed,
    )
    summary = summarize(frames, cell_metrics, permutation_metrics)

    summary_path = args.output_dir / "between_within_summary.csv"
    cells_path = args.output_dir / "within_oblast_month_metrics.csv"
    permutations_path = args.output_dir / "within_cell_permutations.csv.gz"
    metadata_path = args.output_dir / "between_within_manifest.json"
    report_path = args.output_dir / "BETWEEN_WITHIN_DIAGNOSTIC.md"

    summary.to_csv(summary_path, index=False)
    cell_metrics.to_csv(cells_path, index=False)
    permutation_metrics.to_csv(permutations_path, index=False, compression="gzip")

    command = (
        "python -m src.between_within_diagnostic "
        "--baseline-predictions outputs/baseline_oos_predictions.csv.gz "
        "--ablation-predictions outputs/ablation_oos_predictions.csv.gz "
        "--output-dir outputs/between_within "
        f"--permutations {args.permutations} --seed {args.seed}"
    )
    metadata = {
        "baseline_predictions": str(args.baseline_predictions),
        "ablation_predictions": str(args.ablation_predictions),
        "n_oos_predictions_per_model": len(baseline),
        "group_columns": GROUP_COLUMNS,
        "n_groups": len(groups),
        "n_permutations": args.permutations,
        "seed": args.seed,
        "models_refit": False,
        "backtest_modified": False,
        "reproduction_command": command,
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    report_path.write_text(
        make_markdown_report(summary, args.permutations, args.seed, command),
        encoding="utf-8",
    )

    print(summary.to_string(index=False))
    print(f"Saved report: {report_path}")


if __name__ == "__main__":
    main()
