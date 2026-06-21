from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import SGDClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


CATEGORICAL_FEATURES = ["oblast", "weekday", "hour"]


def build_logistic_ablation(
    numeric_features: list[str],
    regularization_alpha: float,
    max_iter: int,
    tolerance: float,
    random_seed: int,
) -> Pipeline:
    """L2-regularized logistic regression fitted with stochastic gradients.

    SGD is an implementation choice for reproducible runtime on the expanding
    panel; the probabilistic model remains binary logistic regression.
    """
    categorical = OneHotEncoder(handle_unknown="ignore")
    numeric = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median", add_indicator=True)),
            ("scaler", StandardScaler()),
        ]
    )
    transform = ColumnTransformer(
        transformers=[
            ("categorical", categorical, CATEGORICAL_FEATURES),
            ("numeric", numeric, numeric_features),
        ]
    )
    model = SGDClassifier(
        loss="log_loss",
        penalty="l2",
        alpha=regularization_alpha,
        max_iter=max_iter,
        tol=tolerance,
        random_state=random_seed,
        shuffle=True,
        average=True,
    )
    return Pipeline([("features", transform), ("model", model)])


def fit_predict_ablation(
    train: pd.DataFrame,
    test: pd.DataFrame,
    numeric_features: list[str],
    regularization_alpha: float,
    max_iter: int,
    tolerance: float,
    random_seed: int,
) -> np.ndarray:
    pipeline = build_logistic_ablation(
        numeric_features,
        regularization_alpha,
        max_iter,
        tolerance,
        random_seed,
    )
    features = CATEGORICAL_FEATURES + numeric_features
    pipeline.fit(train[features], train["target_6h"])
    return pipeline.predict_proba(test[features])[:, 1]
