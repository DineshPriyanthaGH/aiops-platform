from pathlib import Path

import pandas as pd
import joblib

from sklearn.ensemble import IsolationForest


# Project root directory
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Dataset and model directories
DATA_DIR = PROJECT_ROOT / "ml" / "data" / "psm" / "processed"
MODEL_DIR = PROJECT_ROOT / "ml" / "models"

MODEL_DIR.mkdir(parents=True, exist_ok=True)

# Input and output paths
TRAIN_PATH = DATA_DIR / "train_processed.csv"
MODEL_PATH = MODEL_DIR / "psm_isolation_forest.joblib"


def main():
    # Load processed training data
    train_df = pd.read_csv(TRAIN_PATH)

    # Select only ML feature columns
    feature_cols = [
        col for col in train_df.columns
        if col.startswith("feature_")
    ]

    X_train = train_df[feature_cols]

    print("========== TRAINING DATA ==========")
    print("Training rows:", len(X_train))
    print("Features:", len(feature_cols))

    # Create Isolation Forest model
    model = IsolationForest(
        n_estimators=100,
        contamination="auto",
        random_state=42,
        n_jobs=-1,
    )

    print("\nTraining Isolation Forest...")

    # Train model
    model.fit(X_train)

    # Save trained model
    joblib.dump(model, MODEL_PATH)

    print("\n========== TRAINING COMPLETE ==========")
    print("Training rows:", len(X_train))
    print("Features:", len(feature_cols))
    print("Model saved to:", MODEL_PATH)


if __name__ == "__main__":
    main()