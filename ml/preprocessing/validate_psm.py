from pathlib import Path
import pandas as pd

# Project root directory
PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = PROJECT_ROOT / "ml" / "data" / "psm"

TRAIN_PATH = DATA_DIR / "train.csv"
TEST_PATH = DATA_DIR / "test.csv"
LABEL_PATH = DATA_DIR / "test_label.csv"


def main():
    # Check files exist
    for path in [TRAIN_PATH, TEST_PATH, LABEL_PATH]:
        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")

    # Load datasets
    train_df = pd.read_csv(TRAIN_PATH)
    test_df = pd.read_csv(TEST_PATH)
    labels_df = pd.read_csv(LABEL_PATH)

    print("\n========== DATASET SHAPES ==========")
    print("Train:", train_df.shape)
    print("Test:", test_df.shape)
    print("Labels:", labels_df.shape)

    print("\n========== COLUMN CHECK ==========")
    print("Train columns:")
    print(train_df.columns.tolist())

    print("\nTest columns match train:")
    print(train_df.columns.tolist() == test_df.columns.tolist())

    print("\n========== DATA TYPES ==========")
    print(train_df.dtypes)

    print("\n========== MISSING VALUES ==========")
    print("Train missing values:")
    print(train_df.isnull().sum()[train_df.isnull().sum() > 0])

    print("\nTest missing values:")
    print(test_df.isnull().sum()[test_df.isnull().sum() > 0])

    print("\nLabel missing values:")
    print(labels_df.isnull().sum())

    print("\n========== DUPLICATE ROWS ==========")
    print("Train duplicates:", train_df.duplicated().sum())
    print("Test duplicates:", test_df.duplicated().sum())
    print("Label duplicates:", labels_df.duplicated().sum())

    print("\n========== TIMESTAMP CHECK ==========")
    timestamp_col = "timestamp_(min)"

    if timestamp_col in train_df.columns:
        print("Train timestamps sorted:",
              train_df[timestamp_col].is_monotonic_increasing)

    if timestamp_col in test_df.columns:
        print("Test timestamps sorted:",
              test_df[timestamp_col].is_monotonic_increasing)

    if timestamp_col in labels_df.columns:
        print(
            "Test and label timestamps match:",
            test_df[timestamp_col].reset_index(drop=True).equals(
                labels_df[timestamp_col].reset_index(drop=True)
            )
        )

    print("\n========== LABEL DISTRIBUTION ==========")
    if "label" in labels_df.columns:
        print(labels_df["label"].value_counts())
        print("\nLabel percentages:")
        print(labels_df["label"].value_counts(normalize=True) * 100)

    print("\nDataset validation completed.")


if __name__ == "__main__":
    main()