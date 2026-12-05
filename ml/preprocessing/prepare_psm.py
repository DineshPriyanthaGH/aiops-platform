from pathlib import Path

import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
import joblib


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = PROJECT_ROOT / "ml" / "data" / "psm"
OUTPUT_DIR = DATA_DIR / "processed"
ARTIFACT_DIR = PROJECT_ROOT / "ml" / "models"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)


def main():
    train_df = pd.read_csv(DATA_DIR / "train.csv")
    test_df = pd.read_csv(DATA_DIR / "test.csv")

    timestamp_col = "timestamp_(min)"

    feature_cols = [
        col for col in train_df.columns
        if col.startswith("feature_")
    ]

    X_train = train_df[feature_cols]
    X_test = test_df[feature_cols]

    preprocessing_pipeline = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
    ])

    # Fit only on training data
    X_train_processed = preprocessing_pipeline.fit_transform(X_train)

    # Apply the same transformations to test data
    X_test_processed = preprocessing_pipeline.transform(X_test)

    # Convert back to DataFrames
    X_train_processed = pd.DataFrame(
        X_train_processed,
        columns=feature_cols
    )

    X_test_processed = pd.DataFrame(
        X_test_processed,
        columns=feature_cols
    )

    # Preserve timestamps separately
    X_train_processed.insert(
        0,
        timestamp_col,
        train_df[timestamp_col].values
    )

    X_test_processed.insert(
        0,
        timestamp_col,
        test_df[timestamp_col].values
    )

    # Save processed datasets
    X_train_processed.to_csv(
        OUTPUT_DIR / "train_processed.csv",
        index=False
    )

    X_test_processed.to_csv(
        OUTPUT_DIR / "test_processed.csv",
        index=False
    )

    # Save preprocessing pipeline
    joblib.dump(
        preprocessing_pipeline,
        ARTIFACT_DIR / "psm_preprocessing.joblib"
    )

    print("Preprocessing completed.")

    print("Train shape:", X_train_processed.shape)
    print("Test shape:", X_test_processed.shape)

    print(
        "Train missing values:",
        X_train_processed[feature_cols].isnull().sum().sum()
    )

    print(
        "Test missing values:",
        X_test_processed[feature_cols].isnull().sum().sum()
    )

    print("Processed data saved to:", OUTPUT_DIR)


if __name__ == "__main__":
    main()