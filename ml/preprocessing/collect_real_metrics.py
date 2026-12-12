from pathlib import Path
from datetime import datetime, timezone
import time

import requests
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]

OUTPUT_DIR = PROJECT_ROOT / "ml" / "data" / "real_metrics"
OUTPUT_FILE = OUTPUT_DIR / "windows_metrics.csv"

API_URL = "http://localhost:8000/monitoring/metrics"

COLLECTION_INTERVAL = 30  # seconds
COLLECTION_DURATION = 60 * 30  # 30 minutes


def collect_metrics():
    response = requests.get(API_URL, timeout=10)
    response.raise_for_status()

    data = response.json()

    cpu = data["cpu_usage"]
    memory = data["memory_usage"]
    disks = data["disks"]

    disk_c = next(
        (disk for disk in disks if disk["volume"] == "C:"),
        None,
    )

    disk_d = next(
        (disk for disk in disks if disk["volume"] == "D:"),
        None,
    )

    if not cpu["available"] or not memory["available"]:
        raise RuntimeError("CPU or Memory metric unavailable")

    if disk_c is None or disk_d is None:
        raise RuntimeError("C: or D: disk metric unavailable")

    row = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "cpu_usage_percent": cpu["value"],
        "memory_usage_percent": memory["value"],
        "disk_c_usage_percent": disk_c["usage_percent"],
        "disk_d_usage_percent": disk_d["usage_percent"],
    }

    return row


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("========== REAL METRICS COLLECTION ==========")
    print(f"API: {API_URL}")
    print(f"Interval: {COLLECTION_INTERVAL} seconds")
    print(f"Duration: {COLLECTION_DURATION // 60} minutes")
    print(f"Output: {OUTPUT_FILE}")

    start_time = time.time()
    collected_rows = []

    while time.time() - start_time < COLLECTION_DURATION:
        try:
            row = collect_metrics()
            collected_rows.append(row)

            print(
                f"{row['timestamp']} | "
                f"CPU: {row['cpu_usage_percent']:.2f}% | "
                f"Memory: {row['memory_usage_percent']:.2f}% | "
                f"C: {row['disk_c_usage_percent']:.2f}% | "
                f"D: {row['disk_d_usage_percent']:.2f}%"
            )

            pd.DataFrame(collected_rows).to_csv(
                OUTPUT_FILE,
                index=False,
            )

        except Exception as error:
            print(f"Collection error: {error}")

        time.sleep(COLLECTION_INTERVAL)

    print("\n========== COLLECTION COMPLETE ==========")
    print(f"Collected samples: {len(collected_rows)}")
    print(f"Dataset saved to: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()