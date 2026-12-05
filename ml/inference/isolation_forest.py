from pathlib import Path

import joblib
import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]

MODEL_PATH = (
    PROJECT_ROOT
    / "ml"
    / "models"
    / "psm_isolation_forest.joblib"
)

DEFAULT_THRESHOLD = 0.05


class IsolationForestInference:

    def __init__(self, threshold: float = DEFAULT_THRESHOLD):
        self.threshold = threshold

        if not MODEL_PATH.exists():
            raise FileNotFoundError(
                f"Model not found: {MODEL_PATH}"
            )

        self.model = joblib.load(MODEL_PATH)

    def predict(self, features: dict) -> dict:
        """
        Predict anomaly from 25 preprocessed PSM features.

        features example:
        {
            "feature_0": 0.12,
            "feature_1": -0.45,
            ...
            "feature_24": 0.87
        }
        """

        expected_features = [
            f"feature_{i}"
            for i in range(25)
        ]

        missing_features = [
            name
            for name in expected_features
            if name not in features
        ]

        if missing_features:
            raise ValueError(
                f"Missing features: {missing_features}"
            )

        # Preserve the training feature order
        input_data = pd.DataFrame(
            [[features[name] for name in expected_features]],
            columns=expected_features,
        )

        # Higher score = more normal
        anomaly_score = float(
            self.model.decision_function(input_data)[0]
        )

        # Lower score than threshold = anomaly
        is_anomaly = anomaly_score < self.threshold

        return {
            "is_anomaly": bool(is_anomaly),
            "prediction": (
                "anomaly" if is_anomaly else "normal"
            ),
            "anomaly_score": anomaly_score,
            "threshold": self.threshold,
        }


if __name__ == "__main__":
    detector = IsolationForestInference()

    # Test with one processed sample from the PSM test dataset
    test_path = (
        PROJECT_ROOT
        / "ml"
        / "data"
        / "psm"
        / "processed"
        / "test_processed.csv"
    )

    test_df = pd.read_csv(test_path)

    sample = test_df.iloc[0]

    features = {
        f"feature_{i}": float(sample[f"feature_{i}"])
        for i in range(25)
    }

    result = detector.predict(features)

    print("========== INFERENCE RESULT ==========")
    print(result)