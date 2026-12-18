import pandas as pd
from pathlib import Path

data_dir = Path("ml/data")

# Load datasets
normal = pd.read_csv(data_dir / "linux_wsl2_metrics.csv")
stress = pd.read_csv(data_dir / "linux_cpu_stress_samples.csv")

# Keep CPU-related features
normal = normal[["timestamp", "source", "cpu_usage_percent"]].copy()
stress = stress[["timestamp", "source", "cpu_usage_percent"]].copy()

# Assign labels
normal["label"] = 0
stress["label"] = 1

# Combine datasets
dataset = pd.concat([normal, stress], ignore_index=True)

# Sort chronologically
dataset["timestamp"] = pd.to_datetime(dataset["timestamp"], utc=True)
dataset = dataset.sort_values("timestamp").reset_index(drop=True)

# Save dataset
output = data_dir / "linux_cpu_labeled_dataset.csv"
dataset.to_csv(output, index=False)

print("Dataset created:", output)
print("\nDataset shape:", dataset.shape)
print("\nLabel distribution:")
print(dataset["label"].value_counts())
print("\nCPU statistics by label:")
print(dataset.groupby("label")["cpu_usage_percent"].describe())
