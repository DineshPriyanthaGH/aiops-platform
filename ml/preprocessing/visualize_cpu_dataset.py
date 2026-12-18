import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path

df = pd.read_csv("ml/data/linux_cpu_labeled_dataset.csv")

plt.figure(figsize=(12, 5))

for label, name in [(0, "Normal"), (1, "CPU Stress")]:
    subset = df[df["label"] == label]
    plt.scatter(
        subset.index,
        subset["cpu_usage_percent"],
        label=name
    )

plt.title("Linux WSL2 CPU Usage - Normal vs Stress")
plt.xlabel("Sample Index")
plt.ylabel("CPU Usage (%)")
plt.legend()
plt.grid(True, alpha=0.3)
plt.tight_layout()

output = Path("ml/data/linux_cpu_distribution.png")
plt.savefig(output, dpi=150)
plt.show()

print(f"Visualization saved: {output}")
