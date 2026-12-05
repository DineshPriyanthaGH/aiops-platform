from pathlib import Path

import pandas as pd
import matplotlib.pyplot as plt


# Project root
PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = PROJECT_ROOT / "ml" / "data" / "psm"
REPORT_DIR = PROJECT_ROOT / "ml" / "evaluation" / "reports"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

TRAIN_PATH = DATA_DIR / "train.csv"
TEST_PATH = DATA_DIR / "test.csv"
LABEL_PATH = DATA_DIR / "test_label.csv"


def main():
    train_df = pd.read_csv(TRAIN_PATH)
    test_df = pd.read_csv(TEST_PATH)
    labels_df = pd.read_csv(LABEL_PATH)

    feature_cols = [
        col for col in train_df.columns
        if col.startswith("feature_")
    ]

    # 1. Feature statistics
    print("\n========== FEATURE STATISTICS ==========")

    stats = train_df[feature_cols].describe().T

    print(stats)

    stats.to_csv(REPORT_DIR / "feature_statistics.csv")

    # 2. Missing values
    print("\n========== MISSING VALUES ==========")

    missing = train_df[feature_cols].isnull().sum()

    print(missing[missing > 0])

    # 3. Feature distributions
    print("\n========== FEATURE DISTRIBUTIONS ==========")

    train_df[feature_cols].hist(
        bins=50,
        figsize=(18, 14)
    )

    plt.tight_layout()

    plt.savefig(
        REPORT_DIR / "feature_distributions.png",
        dpi=150
    )

    plt.close()

    # 4. Correlation matrix
    print("\n========== CORRELATION MATRIX ==========")

    correlation = train_df[feature_cols].corr()

    correlation.to_csv(
        REPORT_DIR / "feature_correlation.csv"
    )

    plt.figure(figsize=(14, 12))

    plt.imshow(
        correlation,
        aspect="auto",
        interpolation="nearest"
    )

    plt.colorbar()

    plt.xticks(
        range(len(feature_cols)),
        feature_cols,
        rotation=90
    )

    plt.yticks(
        range(len(feature_cols)),
        feature_cols
    )

    plt.title("PSM Feature Correlation")

    plt.tight_layout()

    plt.savefig(
        REPORT_DIR / "feature_correlation.png",
        dpi=150
    )

    plt.close()

    # 5. Normal vs anomaly feature comparison
    merged_df = test_df.merge(
        labels_df,
        on="timestamp_(min)",
        how="inner"
    )

    print("\n========== LABEL COUNTS ==========")

    print(merged_df["label"].value_counts())

    normal_mean = merged_df.loc[
        merged_df["label"] == 0,
        feature_cols
    ].mean()

    anomaly_mean = merged_df.loc[
        merged_df["label"] == 1,
        feature_cols
    ].mean()

    comparison = pd.DataFrame({
        "normal_mean": normal_mean,
        "anomaly_mean": anomaly_mean,
    })

    comparison.to_csv(
        REPORT_DIR / "normal_vs_anomaly.csv"
    )

    print("\nNormal vs anomaly feature means:")

    print(comparison)

    print("\nEDA completed successfully.")

    print(f"Reports saved to: {REPORT_DIR}")


if __name__ == "__main__":
    main()