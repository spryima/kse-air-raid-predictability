from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class SeasonalBaseline:
    alpha: float = 20.0
    minimum_group_observations: int = 30

    def fit(self, train: pd.DataFrame) -> "SeasonalBaseline":
        if train.empty:
            raise ValueError("Cannot fit baseline on an empty training set")
        y = train["target_6h"].astype(float)
        self.global_probability_ = float((y.sum() + 1.0) / (len(y) + 2.0))

        oblast = train.groupby("oblast")["target_6h"].agg(["sum", "count"])
        oblast["probability"] = (
            oblast["sum"] + self.alpha * self.global_probability_
        ) / (oblast["count"] + self.alpha)
        self.oblast_ = oblast

        oh = train.groupby(["oblast", "hour"])["target_6h"].agg(["sum", "count"])
        oh = oh.join(oblast[["probability"]].rename(columns={"probability": "parent"}), on="oblast")
        oh["probability"] = (oh["sum"] + self.alpha * oh["parent"]) / (
            oh["count"] + self.alpha
        )
        self.oblast_hour_ = oh

        owh = train.groupby(["oblast", "weekday", "hour"])["target_6h"].agg(
            ["sum", "count"]
        )
        parent = oh[["probability"]].rename(columns={"probability": "parent"})
        owh = owh.join(parent, on=["oblast", "hour"])
        owh["probability"] = (owh["sum"] + self.alpha * owh["parent"]) / (
            owh["count"] + self.alpha
        )
        self.oblast_weekday_hour_ = owh
        return self

    def predict(self, frame: pd.DataFrame) -> pd.DataFrame:
        result = frame[["oblast", "weekday", "hour"]].copy()
        result["predicted_probability"] = self.global_probability_
        result["fallback_level"] = "global_training_prevalence"

        oblast_lookup = self.oblast_[["count", "probability"]].rename(
            columns={"count": "oblast_count", "probability": "oblast_probability"}
        )
        result = result.join(oblast_lookup, on="oblast")
        mask = result["oblast_count"].fillna(0) >= self.minimum_group_observations
        result.loc[mask, "predicted_probability"] = result.loc[
            mask, "oblast_probability"
        ]
        result.loc[mask, "fallback_level"] = "oblast"

        oh_lookup = self.oblast_hour_[["count", "probability"]].rename(
            columns={"count": "oh_count", "probability": "oh_probability"}
        )
        result = result.join(oh_lookup, on=["oblast", "hour"])
        mask = result["oh_count"].fillna(0) >= self.minimum_group_observations
        result.loc[mask, "predicted_probability"] = result.loc[mask, "oh_probability"]
        result.loc[mask, "fallback_level"] = "oblast_hour"

        owh_lookup = self.oblast_weekday_hour_[["count", "probability"]].rename(
            columns={"count": "owh_count", "probability": "owh_probability"}
        )
        result = result.join(owh_lookup, on=["oblast", "weekday", "hour"])
        mask = result["owh_count"].fillna(0) >= self.minimum_group_observations
        result.loc[mask, "predicted_probability"] = result.loc[
            mask, "owh_probability"
        ]
        result.loc[mask, "fallback_level"] = "oblast_weekday_hour"

        return result[["predicted_probability", "fallback_level"]]
