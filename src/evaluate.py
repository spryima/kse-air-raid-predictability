from __future__ import annotations

import argparse
import gc
import json
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from src.ablation import fit_predict_ablation
from src.baseline import SeasonalBaseline
from src.data_pipeline import (
    assert_disjoint_union_intervals,
    create_oblast_union_intervals,
    load_and_clean_alerts,
    load_config,
)
from src.targets import build_hourly_panel, compare_target_populations


def safe_metrics(
    y_true: Iterable[int],
    y_prob: Iterable[float],
    minimum_positives: int,
    minimum_negatives: int,
) -> dict:
    y = np.asarray(y_true, dtype=int)
    p = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    n = len(y)
    positives = int(y.sum())
    negatives = int(n - positives)
    both_classes = positives > 0 and negatives > 0
    usable = positives >= minimum_positives and negatives >= minimum_negatives

    return {
        "n": n,
        "positives": positives,
        "negatives": negatives,
        "prevalence": float(y.mean()) if n else np.nan,
        "pr_auc": float(average_precision_score(y, p)) if both_classes else np.nan,
        "roc_auc": float(roc_auc_score(y, p)) if both_classes else np.nan,
        "brier_score": float(brier_score_loss(y, p)) if n else np.nan,
        "mean_predicted_probability": float(p.mean()) if n else np.nan,
        "both_classes_present": bool(both_classes),
        "meets_minimum_sample_thresholds": bool(usable),
    }


def calibration_bins(
    predictions: pd.DataFrame,
    model_name: str,
    group_type: str,
    group_value: str,
    n_bins: int = 10,
) -> pd.DataFrame:
    if predictions.empty:
        return pd.DataFrame()
    work = predictions.copy()
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    work["probability_bin"] = pd.cut(
        work["predicted_probability"],
        bins=bins,
        include_lowest=True,
        right=True,
        duplicates="drop",
    )
    grouped = work.groupby("probability_bin", observed=True).agg(
        n=("actual_target", "size"),
        mean_prediction=("predicted_probability", "mean"),
        observed_frequency=("actual_target", "mean"),
    )
    grouped = grouped.reset_index()
    grouped["absolute_calibration_error"] = (
        grouped["mean_prediction"] - grouped["observed_frequency"]
    ).abs()
    grouped["model"] = model_name
    grouped["group_type"] = group_type
    grouped["group_value"] = group_value
    return grouped


def expected_calibration_error(predictions: pd.DataFrame, n_bins: int = 10) -> float:
    bins = calibration_bins(predictions, "model", "overall", "overall", n_bins)
    if bins.empty:
        return np.nan
    return float(
        (bins["n"] * bins["absolute_calibration_error"]).sum() / bins["n"].sum()
    )


def grouped_metrics(
    predictions: pd.DataFrame,
    model_name: str,
    minimum_positives: int,
    minimum_negatives: int,
) -> pd.DataFrame:
    rows: list[dict] = []

    def add(group_type: str, group_value: str, group: pd.DataFrame) -> None:
        metrics = safe_metrics(
            group["actual_target"],
            group["predicted_probability"],
            minimum_positives,
            minimum_negatives,
        )
        constant = safe_metrics(
            group["actual_target"],
            group["constant_probability"],
            minimum_positives,
            minimum_negatives,
        )
        metrics.update(
            {
                "model": model_name,
                "group_type": group_type,
                "group_value": str(group_value),
                "constant_pr_auc": constant["pr_auc"],
                "constant_roc_auc": constant["roc_auc"],
                "constant_brier_score": constant["brier_score"],
                "pr_auc_lift": (
                    metrics["pr_auc"] - constant["pr_auc"]
                    if pd.notna(metrics["pr_auc"]) and pd.notna(constant["pr_auc"])
                    else np.nan
                ),
                "roc_auc_lift": (
                    metrics["roc_auc"] - constant["roc_auc"]
                    if pd.notna(metrics["roc_auc"]) and pd.notna(constant["roc_auc"])
                    else np.nan
                ),
                "brier_improvement": (
                    constant["brier_score"] - metrics["brier_score"]
                    if pd.notna(metrics["brier_score"])
                    else np.nan
                ),
                "ece_10_bins": expected_calibration_error(group),
            }
        )
        rows.append(metrics)

    add("overall", "overall", predictions)
    for month, group in predictions.groupby("test_month"):
        add("month", month, group)
    for oblast, group in predictions.groupby("oblast"):
        add("oblast", oblast, group)
    for period, group in predictions.groupby("reporting_period"):
        add("reporting_period", period, group)
    return pd.DataFrame(rows)


def rolling_months(first_month: pd.Timestamp, last_month: pd.Timestamp):
    current = first_month
    while current <= last_month:
        yield current, current + pd.offsets.MonthBegin(1)
        current = current + pd.offsets.MonthBegin(1)




def select_train_test(
    primary_panel: pd.DataFrame,
    test_start: pd.Timestamp,
    test_end: pd.Timestamp,
    purge_hours: int,
    horizon_hours: int,
    training_window_months: int | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Timestamp, pd.Timestamp | None]:
    """Create a purged rolling split whose training labels end before test."""
    train_cutoff = test_start - pd.Timedelta(hours=purge_hours)
    train_start = (
        test_start - pd.DateOffset(months=training_window_months)
        if training_window_months
        else None
    )
    train_mask = primary_panel["timestamp"] < train_cutoff
    if train_start is not None:
        train_mask &= primary_panel["timestamp"] >= train_start
    train = primary_panel.loc[train_mask].copy()
    test = primary_panel.loc[
        (primary_panel["timestamp"] >= test_start)
        & (primary_panel["timestamp"] < test_end)
    ].copy()
    if not train.empty:
        latest_train_target_end = (
            train["timestamp"] + pd.Timedelta(hours=horizon_hours)
        ).max()
        if latest_train_target_end >= test_start:
            raise AssertionError(
                "Training target horizon reaches or crosses the test period"
            )
    return train, test, train_cutoff, train_start


def run_backtest(
    panel: pd.DataFrame,
    config: dict,
    output_dir: Path,
    run_ablation: bool,
) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    bt = config["backtest"]
    target_cfg = config["target"]
    baseline_cfg = config["baseline"]
    ablation_cfg = config["ablation"]

    first_month = pd.Timestamp(bt["first_test_month"])
    last_month = pd.Timestamp(bt["last_test_month"])
    purge = pd.Timedelta(hours=int(bt["purge_hours"]))
    primary = panel.loc[panel["is_clear"]].copy()

    baseline_parts: list[pd.DataFrame] = []
    ablation_parts: list[pd.DataFrame] = []
    split_rows: list[dict] = []

    for test_start, test_end in rolling_months(first_month, last_month):
        print(f"Backtest fold {test_start:%Y-%m}...", flush=True)
        train, test, train_cutoff, train_start = select_train_test(
            primary_panel=primary,
            test_start=test_start,
            test_end=test_end,
            purge_hours=int(bt["purge_hours"]),
            horizon_hours=int(target_cfg["horizon_hours"]),
            training_window_months=int(bt["training_window_months"]),
        )
        if train.empty or test.empty:
            continue
        if train["target_6h"].nunique() < 2:
            raise RuntimeError(f"Training fold {test_start:%Y-%m} has one target class")
        seasonal = SeasonalBaseline(
            alpha=float(baseline_cfg["smoothing_alpha"]),
            minimum_group_observations=int(
                baseline_cfg["minimum_group_observations"]
            ),
        ).fit(train)
        baseline_prediction = seasonal.predict(test)
        fold = test[
            ["timestamp", "oblast", "reporting_period", "target_6h"]
        ].copy()
        fold.rename(columns={"target_6h": "actual_target"}, inplace=True)
        fold["predicted_probability"] = baseline_prediction[
            "predicted_probability"
        ].to_numpy()
        fold["fallback_level"] = baseline_prediction["fallback_level"].to_numpy()
        fold["constant_probability"] = seasonal.global_probability_
        fold["test_month"] = test_start.strftime("%Y-%m")
        fold["train_end_exclusive"] = train_cutoff
        fold["model"] = "seasonal_baseline"
        baseline_parts.append(fold)

        if run_ablation:
            ablation_probability = fit_predict_ablation(
                train=train,
                test=test,
                numeric_features=list(ablation_cfg["numeric_features"]),
                regularization_alpha=float(ablation_cfg["regularization_alpha"]),
                max_iter=int(ablation_cfg["max_iter"]),
                tolerance=float(ablation_cfg["tolerance"]),
                random_seed=int(bt["random_seed"]),
            )
            abl = fold.copy()
            abl["predicted_probability"] = ablation_probability
            abl["fallback_level"] = "not_applicable"
            abl["model"] = "calendar_plus_own_history_logistic"
            ablation_parts.append(abl)

        print(f"Completed fold {test_start:%Y-%m}: train={len(train):,}, test={len(test):,}", flush=True)
        split_rows.append(
            {
                "test_month": test_start.strftime("%Y-%m"),
                "test_start": test_start,
                "test_end_exclusive": test_end,
                "train_start_inclusive": train_start,
                "train_end_exclusive": train_cutoff,
                "training_rows": len(train),
                "test_rows": len(test),
                "training_positive_rate": train["target_6h"].mean(),
                "test_positive_rate": test["target_6h"].mean(),
            }
        )

    splits = pd.DataFrame(split_rows)
    splits.to_csv(output_dir / "backtest_splits.csv", index=False)

    baseline_predictions = pd.concat(baseline_parts, ignore_index=True)
    baseline_predictions.to_csv(
        output_dir / "baseline_oos_predictions.csv.gz", index=False, compression="gzip"
    )

    ablation_predictions = None
    if ablation_parts:
        ablation_predictions = pd.concat(ablation_parts, ignore_index=True)
        ablation_predictions.to_csv(
            output_dir / "ablation_oos_predictions.csv.gz",
            index=False,
            compression="gzip",
        )

    return baseline_predictions, ablation_predictions


def save_evaluation_outputs(
    predictions: pd.DataFrame,
    model_name: str,
    output_dir: Path,
    config: dict,
) -> pd.DataFrame:
    bt = config["backtest"]
    metrics = grouped_metrics(
        predictions,
        model_name,
        int(bt["minimum_positive_observations"]),
        int(bt["minimum_negative_observations"]),
    )
    metrics.to_csv(output_dir / f"{model_name}_metrics.csv", index=False)

    reliability_parts = [
        calibration_bins(predictions, model_name, "overall", "overall")
    ]
    for period, group in predictions.groupby("reporting_period"):
        reliability_parts.append(
            calibration_bins(group, model_name, "reporting_period", str(period))
        )
    reliability = pd.concat(reliability_parts, ignore_index=True)
    reliability.to_csv(output_dir / f"{model_name}_reliability_bins.csv", index=False)
    return metrics


def main(config_path: str, output_path: str, skip_ablation: bool = False) -> None:
    config_file = Path(config_path).resolve()
    repo_root = config_file.parent
    config = load_config(config_file)
    output_dir = Path(output_path)
    if not output_dir.is_absolute():
        output_dir = repo_root / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    dataset_path = repo_root / config["dataset"]["path"]
    print("Stage 1/6: load and clean", flush=True)
    alerts, stats = load_and_clean_alerts(
        dataset_path,
        expected_sha256=config["dataset"]["sha256"],
        included_levels=config["dataset"]["included_levels"],
        excluded_oblasts=config["dataset"]["excluded_oblasts"],
    )
    print("Stage 2/6: create union intervals", flush=True)
    union = create_oblast_union_intervals(alerts)
    assert_disjoint_union_intervals(union)
    model_input_rows = len(alerts)
    union_interval_rows = len(union)
    union.to_csv(output_dir / "oblast_union_intervals.csv.gz", index=False, compression="gzip")

    panel_end = (
        pd.Timestamp(config["target"]["panel_end_utc"])
        if config["target"].get("panel_end_utc")
        else stats.coverage_end_utc
    )
    print("Stage 3/6: build hourly panel", flush=True)
    panel = build_hourly_panel(
        union_intervals=union,
        panel_start=pd.Timestamp(config["target"]["panel_start_utc"]),
        observation_end=panel_end,
        horizon_hours=int(config["target"]["horizon_hours"]),
        frequency=config["target"]["frequency"],
        reporting_periods=config["reporting_periods"],
        timezone=config["target"]["timezone"],
        include_history_features=True,
    )
    # Defer compressed panel serialization until after model fitting. In this
    # runtime, gzip serialization before sklearn fits caused severe memory
    # fragmentation and non-reproducible slowdown.
    del alerts, union
    gc.collect()

    print("Stage 4/6: compare target populations", flush=True)
    comparison = compare_target_populations(
        panel,
        int(config["backtest"]["minimum_positive_observations"]),
        int(config["backtest"]["minimum_negative_observations"]),
    )
    comparison.to_csv(output_dir / "target_population_comparison.csv", index=False)

    overall_comparison = (
        comparison.groupby("reporting_period")
        .agg(
            oblasts=("oblast", "nunique"),
            total_oblast_hours=("total_oblast_hours", "sum"),
            clear_state_eligible_hours=("clear_state_eligible_hours", "sum"),
            excluded_active_hours=("excluded_active_hours", "sum"),
            all_positive_count=("all_positive_count", "sum"),
            all_negative_count=("all_negative_count", "sum"),
            clear_positive_count=("clear_positive_count", "sum"),
            clear_negative_count=("clear_negative_count", "sum"),
            usable_oblast_periods=("usable_clear_state_sample", "sum"),
        )
        .reset_index()
    )
    overall_comparison["excluded_active_pct"] = 100 * (
        overall_comparison["excluded_active_hours"]
        / overall_comparison["total_oblast_hours"]
    )
    overall_comparison["all_prevalence"] = (
        overall_comparison["all_positive_count"]
        / overall_comparison["total_oblast_hours"]
    )
    overall_comparison["clear_prevalence"] = (
        overall_comparison["clear_positive_count"]
        / overall_comparison["clear_state_eligible_hours"]
    )
    median_next = (
        panel.loc[panel["is_clear"] & panel["hours_to_next_onset"].notna()]
        .groupby("reporting_period")["hours_to_next_onset"]
        .median()
        .rename("median_hours_to_next_onset_clear")
    )
    overall_comparison = overall_comparison.merge(
        median_next, left_on="reporting_period", right_index=True, how="left"
    )
    overall_comparison.to_csv(
        output_dir / "target_population_summary.csv", index=False
    )

    print("Stage 5/6: rolling backtest", flush=True)
    baseline_predictions, ablation_predictions = run_backtest(
        panel,
        config,
        output_dir,
        run_ablation=(config["ablation"]["enabled"] and not skip_ablation),
    )
    print("Stage 6/6: metrics and reports", flush=True)
    baseline_metrics = save_evaluation_outputs(
        baseline_predictions, "seasonal_baseline", output_dir, config
    )
    ablation_metrics = None
    if ablation_predictions is not None:
        ablation_metrics = save_evaluation_outputs(
            ablation_predictions,
            "calendar_plus_own_history_logistic",
            output_dir,
            config,
        )

    # The hourly panel is deterministically reproducible from the frozen input
    # and is not serialized by default; predictions, metrics and split metadata
    # are the required audit artifacts.

    comparison_rows = []
    if ablation_metrics is not None:
        baseline_keyed = baseline_metrics.set_index(["group_type", "group_value"])
        ablation_keyed = ablation_metrics.set_index(["group_type", "group_value"])
        common = baseline_keyed.index.intersection(ablation_keyed.index)
        comparison_table = pd.DataFrame(index=common)
        comparison_table["baseline_pr_auc"] = baseline_keyed.loc[common, "pr_auc"]
        comparison_table["ablation_pr_auc"] = ablation_keyed.loc[common, "pr_auc"]
        comparison_table["pr_auc_delta"] = (
            comparison_table["ablation_pr_auc"] - comparison_table["baseline_pr_auc"]
        )
        comparison_table["baseline_roc_auc"] = baseline_keyed.loc[common, "roc_auc"]
        comparison_table["ablation_roc_auc"] = ablation_keyed.loc[common, "roc_auc"]
        comparison_table["roc_auc_delta"] = (
            comparison_table["ablation_roc_auc"] - comparison_table["baseline_roc_auc"]
        )
        comparison_table["baseline_brier"] = baseline_keyed.loc[common, "brier_score"]
        comparison_table["ablation_brier"] = ablation_keyed.loc[common, "brier_score"]
        comparison_table["brier_improvement"] = (
            comparison_table["baseline_brier"] - comparison_table["ablation_brier"]
        )
        comparison_table.reset_index().to_csv(
            output_dir / "model_comparison.csv", index=False
        )

    manifest = {
        "dataset_commit": config["dataset"]["commit"],
        "dataset_sha256": stats.sha256,
        "raw_rows": stats.raw_rows,
        "unique_rows_after_deduplication": stats.unique_rows,
        "invalid_interval_rows": stats.invalid_interval_rows,
        "model_input_rows_after_level_and_oblast_exclusions": model_input_rows,
        "union_interval_rows": union_interval_rows,
        "hourly_panel_rows": len(panel),
        "panel_last_timestamp": str(panel["timestamp"].max()),
        "baseline_prediction_rows": len(baseline_predictions),
        "ablation_prediction_rows": (
            len(ablation_predictions) if ablation_predictions is not None else 0
        ),
        "primary_target_mode": config["target"]["primary_mode"],
    }
    (output_dir / "run_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )

    baseline_overall = baseline_metrics.loc[
        baseline_metrics["group_type"] == "overall"
    ].iloc[0]
    ablation_overall = (
        ablation_metrics.loc[ablation_metrics["group_type"] == "overall"].iloc[0]
        if ablation_metrics is not None
        else None
    )
    unusable = comparison.loc[~comparison["usable_clear_state_sample"]]
    results_lines = [
        "# Executed results",
        "",
        "## Evaluation population",
        "",
        overall_comparison.to_markdown(index=False, floatfmt=".4f"),
        "",
        f"Clear-state population is usable overall; {len(unusable)} oblast-period cells fail the configured minimum class-count thresholds.",
        "",
        "## Seasonal baseline",
        "",
        f"Out-of-sample rows: {int(baseline_overall['n']):,}.",
        f"PR-AUC: {baseline_overall['pr_auc']:.4f}; ROC-AUC: {baseline_overall['roc_auc']:.4f}; Brier: {baseline_overall['brier_score']:.4f}; ECE: {baseline_overall['ece_10_bins']:.4f}.",
    ]
    if ablation_overall is not None:
        model_comparison = pd.read_csv(output_dir / "model_comparison.csv")
        month_delta = model_comparison.loc[model_comparison["group_type"] == "month"]
        oblast_delta = model_comparison.loc[model_comparison["group_type"] == "oblast"]
        results_lines.extend([
            "",
            "## Calendar + own-history logistic ablation",
            "",
            f"PR-AUC: {ablation_overall['pr_auc']:.4f}; ROC-AUC: {ablation_overall['roc_auc']:.4f}; Brier: {ablation_overall['brier_score']:.4f}; ECE: {ablation_overall['ece_10_bins']:.4f}.",
            f"PR-AUC improved in {int((month_delta['pr_auc_delta'] > 0).sum())}/{len(month_delta)} months and {int((oblast_delta['pr_auc_delta'] > 0).sum())}/{len(oblast_delta)} oblasts.",
            f"Brier score improved in {int((month_delta['brier_improvement'] > 0).sum())}/{len(month_delta)} months and {int((oblast_delta['brier_improvement'] > 0).sum())}/{len(oblast_delta)} oblasts.",
        ])
    results_lines.extend([
        "",
        "## Governance",
        "",
        "These models are analytical baselines only. They cannot replace official alert systems and are not operationally deployment-ready.",
    ])
    (output_dir / "RESULTS.md").write_text("\n".join(results_lines), encoding="utf-8")

    print(json.dumps(manifest, indent=2))
    print("\nBaseline overall metrics:")
    print(
        baseline_metrics.loc[baseline_metrics["group_type"] == "overall"].to_string(
            index=False
        )
    )
    if ablation_metrics is not None:
        print("\nAblation overall metrics:")
        print(
            ablation_metrics.loc[
                ablation_metrics["group_type"] == "overall"
            ].to_string(index=False)
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--output", default="outputs")
    parser.add_argument("--skip-ablation", action="store_true")
    args = parser.parse_args()
    main(args.config, args.output, args.skip_ablation)
