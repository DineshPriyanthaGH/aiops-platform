import csv
import time
import urllib.parse
import urllib.request
import json
from datetime import datetime, timezone
from pathlib import Path


PROMETHEUS_URL = "http://localhost:9090"
COLLECTION_DURATION_MINUTES = 30
COLLECTION_INTERVAL_SECONDS = 30

OUTPUT_FILE = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "linux_wsl2_metrics.csv"
)

METRICS = {
    "cpu_usage_percent": (
        '100 * (1 - avg by(instance) '
        '(rate(node_cpu_seconds_total{mode="idle"}[1m])))'
    ),
    "memory_usage_percent": (
        '100 * (1 - node_memory_MemAvailable_bytes '
        '/ node_memory_MemTotal_bytes)'
    ),
    "network_receive_bytes_per_sec": (
        'sum(rate(node_network_receive_bytes_total'
        '{device="eth0"}[1m]))'
    ),
    "network_transmit_bytes_per_sec": (
        'sum(rate(node_network_transmit_bytes_total'
        '{device="eth0"}[1m]))'
    ),
}


def query_prometheus(promql):
    encoded_query = urllib.parse.urlencode({"query": promql})
    url = f"{PROMETHEUS_URL}/api/v1/query?{encoded_query}"

    with urllib.request.urlopen(url, timeout=10) as response:
        data = json.loads(response.read().decode("utf-8"))

    if data.get("status") != "success":
        raise RuntimeError(f"Prometheus query failed: {data}")

    results = data["data"]["result"]

    if not results:
        raise RuntimeError(f"No data returned for query: {promql}")

    return float(results[0]["value"][1])


def collect_sample():
    sample = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": "linux_wsl2",
    }

    for metric_name, query in METRICS.items():
        sample[metric_name] = query_prometheus(query)

    return sample


def main():
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "timestamp",
        "source",
        "cpu_usage_percent",
        "memory_usage_percent",
        "network_receive_bytes_per_sec",
        "network_transmit_bytes_per_sec",
    ]

    duration_seconds = COLLECTION_DURATION_MINUTES * 60
    start_time = time.time()
    end_time = start_time + duration_seconds

    print("Linux/WSL2 metrics collection started.")
    print(f"Prometheus: {PROMETHEUS_URL}")
    print(f"Output: {OUTPUT_FILE}")
    print(f"Duration: {COLLECTION_DURATION_MINUTES} minutes")
    print(f"Interval: {COLLECTION_INTERVAL_SECONDS} seconds")
    print("Waiting for valid rate metrics...")

    # Wait for the 1-minute rate window to have enough data.
    time.sleep(65)

    file_exists = OUTPUT_FILE.exists()

    with OUTPUT_FILE.open(
        mode="a",
        newline="",
        encoding="utf-8",
    ) as csv_file:
        writer = csv.DictWriter(
            csv_file,
            fieldnames=fieldnames,
        )

        if not file_exists or OUTPUT_FILE.stat().st_size == 0:
            writer.writeheader()

        while time.time() < end_time:
            try:
                sample = collect_sample()
                writer.writerow(sample)
                csv_file.flush()

                print(
                    f"[{sample['timestamp']}] "
                    f"CPU={sample['cpu_usage_percent']:.2f}% | "
                    f"Memory={sample['memory_usage_percent']:.2f}% | "
                    f"RX={sample['network_receive_bytes_per_sec']:.2f} B/s | "
                    f"TX={sample['network_transmit_bytes_per_sec']:.2f} B/s"
                )

            except Exception as error:
                print(f"Collection error: {error}")

            time.sleep(COLLECTION_INTERVAL_SECONDS)

    print("Collection completed.")
    print(f"Saved dataset: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()