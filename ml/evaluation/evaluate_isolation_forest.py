from pathlib import Path

import joblib
import pandas as pd

from sklearn.metrics import (
    classification_report,
    confusion_matrix,
    accuracy_score,
)


# Project paths
PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = PROJECT_ROOT / "ml" / "data" / "psm" / "processed"
MODEL_PATH = PROJECT_ROOT / "ml" / "models" / "psm_isolation_forest.joblib"
REPORT_DIR = PROJECT_ROOT / "ml" / "evaluation" / "reports"

TEST_PATH = DATA_DIR / "test_processed.csv"
LABEL_PATH = PROJECT_ROOT / "ml" / "data" / "psm" / "test_label.csv"


def main():
    print("========== MODEL EVALUATION ==========")

    # Load trained model
    print("\nLoading trained model...")
    model = joblib.load(MODEL_PATH)

    # Load test data
    print("Loading test dataset...")
    test_df = pd.read_csv(TEST_PATH)
    labels_df = pd.read_csv(LABEL_PATH)

    # Select features
    feature_cols = [
        col for col in test_df.columns
        if col.startswith("feature_")
    ]

    X_test = test_df[feature_cols]

    # Get actual labels
    y_true = labels_df["label"].astype(int)

    # Isolation Forest predictions:
    #  1 = normal
    # -1 = anomaly
    predictions = model.predict(X_test)

    # Convert to:
    # 0 = normal
    # 1 = anomaly
    y_pred = (predictions == -1).astype(int)

    # Evaluation metrics
    accuracy = accuracy_score(y_true, y_pred)

    print("\n========== RESULTS ==========")
    print(f"Test samples: {len(X_test)}")
    print(f"Features: {len(feature_cols)}")
    print(f"Accuracy: {accuracy:.4f}")

    print("\n========== CLASSIFICATION REPORT ==========")

    report = classification_report(
        y_true,
        y_pred,
        target_names=["Normal", "Anomaly"],
        zero_division=0,
    )

    print(report)

    print("\n========== CONFUSION MATRIX ==========")

    matrix = confusion_matrix(y_true, y_pred)

    print(matrix)

    # Save evaluation report
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    report_path = REPORT_DIR / "isolation_forest_evaluation.txt"

    with open(report_path, "w", encoding="utf-8") as file:
        file.write("Isolation Forest Evaluation\n\n")
        file.write(f"Test samples: {len(X_test)}\n")
        file.write(f"Features: {len(feature_cols)}\n")
        file.write(f"Accuracy: {accuracy:.4f}\n\n")
        file.write("Classification Report:\n")
        file.write(report)
        file.write("\nConfusion Matrix:\n")
        file.write(str(matrix))

    print(f"\nEvaluation report saved to: {report_path}")


if __name__ == "__main__":
    main()