import pandas as pd

from src.baseline import SeasonalBaseline
from src.evaluate import select_train_test


def test_seasonal_baseline_fallback_hierarchy():
    train = pd.DataFrame(
        {
            "oblast": ["A"] * 40,
            "weekday": [0] * 40,
            "hour": [1] * 40,
            "target_6h": [0, 1] * 20,
        }
    )
    model = SeasonalBaseline(alpha=20.0, minimum_group_observations=30).fit(train)
    test = pd.DataFrame(
        {
            "oblast": ["A", "A", "B"],
            "weekday": [0, 2, 0],
            "hour": [1, 1, 1],
        }
    )
    prediction = model.predict(test)
    assert prediction["fallback_level"].tolist() == [
        "oblast_weekday_hour",
        "oblast_hour",
        "global_training_prevalence",
    ]


def test_train_test_boundary_protection_uses_strict_purge():
    timestamps = pd.date_range("2025-01-01T00:00:00Z", periods=72, freq="h")
    panel = pd.DataFrame(
        {
            "timestamp": timestamps,
            "target_6h": [0, 1] * 36,
            "is_clear": True,
        }
    )
    test_start = pd.Timestamp("2025-01-03T00:00:00Z")
    test_end = pd.Timestamp("2025-01-04T00:00:00Z")
    train, test, cutoff, train_start = select_train_test(
        panel, test_start, test_end, purge_hours=6, horizon_hours=6,
        training_window_months=1,
    )
    assert cutoff == pd.Timestamp("2025-01-02T18:00:00Z")
    assert train_start == pd.Timestamp("2024-12-03T00:00:00Z")
    assert train["timestamp"].max() == pd.Timestamp("2025-01-02T17:00:00Z")
    assert (train["timestamp"] + pd.Timedelta(hours=6)).max() < test_start
    assert test["timestamp"].min() == test_start


def test_single_class_auc_metrics_are_undefined():
    import numpy as np
    from src.evaluate import safe_metrics

    metrics = safe_metrics(
        y_true=[1, 1, 1],
        y_prob=[0.2, 0.5, 0.8],
        minimum_positives=1,
        minimum_negatives=1,
    )
    assert np.isnan(metrics["pr_auc"])
    assert np.isnan(metrics["roc_auc"])
    assert metrics["both_classes_present"] is False
    assert metrics["meets_minimum_sample_thresholds"] is False
