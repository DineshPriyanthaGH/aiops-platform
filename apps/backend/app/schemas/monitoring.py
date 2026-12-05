from datetime import datetime

from pydantic import BaseModel, Field


class MetricReading(BaseModel):
    """Structured reading for a single infrastructure metric from Prometheus."""

    available: bool = Field(
        ...,
        description="Whether Prometheus returned a valid numeric value for this metric.",
    )
    value: float | None = Field(
        default=None,
        description="Latest metric value, or null when the metric is unavailable.",
        examples=[18.42],
    )
    unit: str = Field(
        ...,
        description="Unit of measurement for the metric value (e.g., percent).",
        examples=["percent"],
    )
    query: str = Field(
        ...,
        description="PromQL expression executed to retrieve this metric.",
    )
    message: str | None = Field(
        default=None,
        description="Optional diagnostic note when the metric is unavailable.",
    )


class DiskMetricReading(BaseModel):
    """Structured disk reading for a single Windows logical volume from Prometheus."""

    volume: str = Field(
        ...,
        description="Windows logical disk volume label (e.g., C:, D:).",
        examples=["C:"],
    )
    available: bool = Field(
        ...,
        description="Whether Prometheus returned valid disk metrics for this volume.",
    )
    total_bytes: int | None = Field(
        default=None,
        description="Total volume capacity in bytes, or null when unavailable.",
        examples=[512110190592],
    )
    free_bytes: int | None = Field(
        default=None,
        description="Available free space on the volume in bytes, or null when unavailable.",
        examples=[214748364800],
    )
    usage_percent: float | None = Field(
        default=None,
        description="Disk utilization percentage for this volume, or null when unavailable.",
        examples=[58.07],
    )
    unit: str = Field(
        default="percent",
        description="Unit of measurement for `usage_percent`.",
        examples=["percent"],
    )
    query: str = Field(
        ...,
        description="PromQL expression executed to calculate disk usage percentage.",
    )
    message: str | None = Field(
        default=None,
        description="Optional diagnostic note when disk metrics are unavailable.",
    )


class TargetHealth(BaseModel):
    """Health status of a single Prometheus scrape target."""

    job: str = Field(
        ...,
        description="Prometheus scrape job name.",
        examples=["node-exporter"],
    )
    instance: str = Field(
        ...,
        description="Target host and port reported by Prometheus.",
        examples=["node-exporter:9100"],
    )
    status: str = Field(
        ...,
        description="Health state derived from the `up` metric (`up` or `down`).",
        examples=["up"],
    )
    value: int = Field(
        ...,
        description="Raw Prometheus `up` metric value (1 for up, 0 for down).",
        examples=[1],
    )


class MonitoringMetricsResponse(BaseModel):
    """Aggregated infrastructure metrics snapshot from Prometheus."""

    status: str = Field(
        ...,
        description=(
            "Overall collection status: `ok` when all metrics are available and targets "
            "are up, or `degraded` when any metric is unavailable or a target is down."
        ),
        examples=["ok"],
    )
    source: str = Field(
        default="prometheus",
        description="Metrics backend source identifier.",
        examples=["prometheus"],
    )
    collected_at: datetime = Field(
        ...,
        description="UTC timestamp when the metrics snapshot was collected.",
    )
    cpu_usage: MetricReading = Field(
        ...,
        description="Host CPU utilization percentage from Node Exporter.",
    )
    memory_usage: MetricReading = Field(
        ...,
        description="Host memory utilization percentage from Node Exporter.",
    )
    disk_usage: MetricReading = Field(
        ...,
        description=(
            "Primary Windows system volume (C:) disk utilization percentage from "
            "Windows Exporter (retained for backward compatibility)."
        ),
    )
    disks: list[DiskMetricReading] = Field(
        default_factory=list,
        description=(
            "Per-volume disk readings (C: and D:) collected from Windows Exporter, "
            "including total size, free space, and usage percentage."
        ),
    )
    targets: list[TargetHealth] = Field(
        default_factory=list,
        description="Health status of Prometheus scrape targets from the `up` metric.",
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Human-readable warnings for any missing metrics or unhealthy targets.",
    )
