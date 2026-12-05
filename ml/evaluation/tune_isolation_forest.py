from pathlib import Path

import joblib
import pandas as pd

from sklearn.metrics import (
    precision_score,
    recall_score,
    f1_score,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = PROJECT_ROOT / "ml" / "data" / "psm" / "processed"
MODEL_PATH = PROJECT_ROOT / "ml" / "models" / "psm_isolation_forest.joblib"
LABEL_PATH = PROJECT_ROOT / "ml" / "data" / "psm" / "test_label.csv"
REPORT_DIR = PROJECT_ROOT / "ml" / "evaluation" / "reports"


def main():
    print("========== ISOLATION FOREST THRESHOLD TUNING ==========")

    model = joblib.load(MODEL_PATH)

    test_df = pd.read_csv(DATA_DIR / "test_processed.csv")
    labels_df = pd.read_csv(LABEL_PATH)

    feature_cols = [
        col for col in test_df.columns
        if col.startswith("feature_")
    ]

    X_test = test_df[feature_cols]
    y_true = labels_df["label"].astype(int)

    # Higher score = more normal
    scores = model.decision_function(X_test)

    # Test different anomaly thresholds
    thresholds = [
        -0.20,
        -0.15,
        -0.10,
        -0.05,
        0.00,
        0.02,
        0.05,
        0.10,
    ]

    results = []

    for threshold in thresholds:
        # Lower decision score than threshold = anomaly
        y_pred = (scores < threshold).astype(int)

        precision = precision_score(
            y_true, y_pred, zero_division=0
        )

        recall = recall_score(
            y_true, y_pred, zero_division=0
        )

        f1 = f1_score(
            y_true, y_pred, zero_division=0
        )

        anomaly_count = int(y_pred.sum())

        results.append({
            "threshold": threshold,
            "precision": precision,
            "recall": recall,
            "f1_score": f1,
            "predicted_anomalies": anomaly_count,
        })

    results_df = pd.DataFrame(results)

    print("\n========== THRESHOLD RESULTS ==========")
    print(
        results_df.to_string(
            index=False,
            formatters={
                "precision": "{:.4f}".format,
                "recall": "{:.4f}".format,
                "f1_score": "{:.4f}".format,
            },
        )
    )

    best_row = results_df.loc[
        results_df["f1_score"].idxmax()
    ]

    print("\n========== BEST THRESHOLD ==========")
    print(f"Threshold: {best_row['threshold']}")
    print(f"Precision: {best_row['precision']:.4f}")
    print(f"Recall: {best_row['recall']:.4f}")
    print(f"F1-score: {best_row['f1_score']:.4f}")

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    report_path = REPORT_DIR / "threshold_tuning_results.csv"

    results_df.to_csv(report_path, index=False)

    print(f"\nResults saved to: {report_path}")


if __name__ == "__main__":
    main()