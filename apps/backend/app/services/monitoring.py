import asyncio
from datetime import datetime, timezone
import logging
import math
import os
from typing import Any

from dotenv import load_dotenv
import httpx

from app.schemas.monitoring import (
    DiskMetricReading,
    MetricReading,
    MonitoringMetricsResponse,
    TargetHealth,
)

load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_PROMETHEUS_URL = "http://localhost:9090"
DEFAULT_TIMEOUT_SECONDS = 5.0

CPU_USAGE_QUERY = '100 - (avg(rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)'
MEMORY_USAGE_QUERY = "(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100"
WINDOWS_EXPORTER_JOB = "windows"
WINDOWS_DISK_VOLUMES: tuple[str, ...] = ("C:", "D:")


def build_windows_disk_usage_query(volume: str) -> str:
    """Build the Windows Exporter PromQL disk usage percentage query for a volume."""
    return (
        "100 * (1 - ("
        f'windows_logical_disk_free_bytes{{job="{WINDOWS_EXPORTER_JOB}",volume="{volume}"}} '
        "/ "
        f'windows_logical_disk_size_bytes{{job="{WINDOWS_EXPORTER_JOB}",volume="{volume}"}}'
        "))"
    )


DISK_USAGE_QUERY = build_windows_disk_usage_query("C:")
WINDOWS_DISK_SIZE_QUERY = (
    f'windows_logical_disk_size_bytes{{job="{WINDOWS_EXPORTER_JOB}",volume=~"C:|D:"}}'
)
WINDOWS_DISK_FREE_QUERY = (
    f'windows_logical_disk_free_bytes{{job="{WINDOWS_EXPORTER_JOB}",volume=~"C:|D:"}}'
)
TARGET_HEALTH_QUERY = "up"


class MonitoringError(Exception):
    """Base exception for Prometheus monitoring service errors."""


class PrometheusConnectionError(MonitoringError):
    """Raised when Prometheus cannot be reached or times out."""


class PrometheusHTTPError(MonitoringError):
    """Raised when Prometheus responds with a non-success HTTP status code."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class PrometheusAPIError(MonitoringError):
    """Raised when Prometheus returns an API error or malformed response payload."""


def get_prometheus_url() -> str:
    """Return the configured Prometheus base URL from the environment."""
    raw_url = os.getenv("PROMETHEUS_URL", DEFAULT_PROMETHEUS_URL).strip()
    return (raw_url or DEFAULT_PROMETHEUS_URL).rstrip("/")


class PrometheusMonitoringService:
    """Asynchronous client for querying metrics from the Prometheus HTTP API."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        """Initialize the monitoring service with an optional reusable HTTP client.

        Args:
            base_url: Base URL of the Prometheus server. Defaults to `PROMETHEUS_URL`
                or `http://localhost:9090`.
            timeout: HTTP request timeout in seconds when creating an internal client.
            client: Optional pre-configured `httpx.AsyncClient` (useful for tests or
                shared lifecycle management).
        """
        self.base_url = (base_url or get_prometheus_url()).rstrip("/")
        self.timeout = timeout
        self._client = client
        self._owns_client = client is None

    async def _get_client(self) -> httpx.AsyncClient:
        """Return the reusable AsyncClient, creating it lazily if needed."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout,
            )
            self._owns_client = True
        return self._client

    async def aclose(self) -> None:
        """Close the underlying HTTP client if this service created it."""
        if self._owns_client and self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    async def __aenter__(self) -> "PrometheusMonitoringService":
        await self._get_client()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.aclose()

    async def query(self, promql: str) -> list[dict[str, Any]]:
        """Execute an instant PromQL query against `/api/v1/query`.

        Args:
            promql: PromQL query string to evaluate.

        Returns:
            List of metric result objects from Prometheus `data.result`.

        Raises:
            PrometheusConnectionError: On network failure or request timeout.
            PrometheusHTTPError: On HTTP 4xx/5xx responses from Prometheus.
            PrometheusAPIError: On invalid JSON, unexpected structure, or
                Prometheus `status != "success"`.
        """
        client = await self._get_client()
        try:
            response = await client.get(
                "/api/v1/query",
                params={"query": promql},
            )
        except httpx.TimeoutException as exc:
            logger.error("Timed out querying Prometheus at %s for query=%s", self.base_url, promql)
            raise PrometheusConnectionError(
                "Timed out while waiting for a response from Prometheus."
            ) from exc
        except httpx.RequestError as exc:
            logger.error(
                "Failed to connect to Prometheus at %s: %s",
                self.base_url,
                exc,
            )
            raise PrometheusConnectionError(
                "Unable to connect to Prometheus monitoring server."
            ) from exc

        if response.is_error:
            logger.error(
                "Prometheus returned HTTP %s for query=%s",
                response.status_code,
                promql,
            )
            raise PrometheusHTTPError(
                f"Prometheus returned HTTP status {response.status_code}.",
                status_code=response.status_code,
            )

        try:
            payload = response.json()
        except ValueError as exc:
            logger.error("Prometheus returned invalid JSON for query=%s", promql)
            raise PrometheusAPIError("Prometheus returned an invalid JSON response.") from exc

        if not isinstance(payload, dict):
            raise PrometheusAPIError("Unexpected Prometheus response format.")

        api_status = payload.get("status")
        if api_status != "success":
            error_type = payload.get("errorType", "unknown_error")
            error_message = payload.get("error", "Prometheus query failed.")
            logger.error(
                "Prometheus API error (%s) for query=%s: %s",
                error_type,
                promql,
                error_message,
            )
            raise PrometheusAPIError(f"Prometheus API error ({error_type}): {error_message}")

        data = payload.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("result"), list):
            raise PrometheusAPIError("Prometheus response is missing a valid 'data.result' list.")

        return data["result"]

    @staticmethod
    def _extract_scalar_value(results: list[dict[str, Any]]) -> float | None:
        """Extract the first valid numeric sample from a Prometheus vector result."""
        for item in results:
            if not isinstance(item, dict):
                continue
            value_pair = item.get("value")
            if not isinstance(value_pair, list) or len(value_pair) < 2:
                continue
            try:
                numeric = float(value_pair[1])
            except (TypeError, ValueError):
                continue
            if not math.isfinite(numeric):
                continue
            return round(numeric, 2)
        return None

    @staticmethod
    def _build_percentage_metric(
        *,
        name: str,
        promql: str,
        results: list[dict[str, Any]],
    ) -> MetricReading:
        """Convert a Prometheus query result into a structured percentage MetricReading."""
        value = PrometheusMonitoringService._extract_scalar_value(results)
        if value is None:
            return MetricReading(
                available=False,
                value=None,
                unit="percent",
                query=promql,
                message=(
                    f"{name} metric is currently unavailable from Prometheus "
                    "(no data returned by Node Exporter)."
                ),
            )
        return MetricReading(
            available=True,
            value=value,
            unit="percent",
            query=promql,
            message=None,
        )

    @staticmethod
    def _extract_volume_bytes(results: list[dict[str, Any]]) -> dict[str, int]:
        """Map Windows volume labels (e.g. 'C:', 'D:') to integer byte counts."""
        values_by_volume: dict[str, int] = {}
        for item in results:
            if not isinstance(item, dict):
                continue
            metric_labels = item.get("metric")
            value_pair = item.get("value")
            if (
                not isinstance(metric_labels, dict)
                or not isinstance(value_pair, list)
                or len(value_pair) < 2
            ):
                continue
            volume = metric_labels.get("volume")
            if not isinstance(volume, str) or not volume:
                continue
            try:
                numeric = float(value_pair[1])
            except (TypeError, ValueError):
                continue
            if not math.isfinite(numeric) or numeric < 0:
                continue
            values_by_volume[volume] = int(numeric)
        return values_by_volume

    @staticmethod
    def _build_windows_disk_reading(
        *,
        volume: str,
        promql: str,
        usage_results: list[dict[str, Any]],
        total_bytes: int | None,
        free_bytes: int | None,
    ) -> DiskMetricReading:
        """Build a structured DiskMetricReading for a Windows logical volume."""
        usage_percent = PrometheusMonitoringService._extract_scalar_value(usage_results)
        if usage_percent is None:
            return DiskMetricReading(
                volume=volume,
                available=False,
                total_bytes=total_bytes,
                free_bytes=free_bytes,
                usage_percent=None,
                unit="percent",
                query=promql,
                message=(
                    f"Disk usage metric for volume {volume} is currently unavailable "
                    "from Prometheus (no data returned by Windows Exporter)."
                ),
            )
        return DiskMetricReading(
            volume=volume,
            available=True,
            total_bytes=total_bytes,
            free_bytes=free_bytes,
            usage_percent=usage_percent,
            unit="percent",
            query=promql,
            message=None,
        )

    @staticmethod
    def _parse_target_health(results: list[dict[str, Any]]) -> list[TargetHealth]:
        """Parse Prometheus `up` metric samples into TargetHealth entries."""
        targets: list[TargetHealth] = []
        for item in results:
            if not isinstance(item, dict):
                continue
            metric_labels = item.get("metric")
            value_pair = item.get("value")
            if not isinstance(metric_labels, dict) or not isinstance(value_pair, list) or len(value_pair) < 2:
                continue
            try:
                raw_value = int(float(value_pair[1]))
            except (TypeError, ValueError):
                continue
            targets.append(
                TargetHealth(
                    job=str(metric_labels.get("job", "unknown")),
                    instance=str(metric_labels.get("instance", "unknown")),
                    status="up" if raw_value == 1 else "down",
                    value=raw_value,
                )
            )
        return targets

    async def get_infrastructure_metrics(self) -> MonitoringMetricsResponse:
        """Query Prometheus for CPU, memory, Windows disk usage (C:, D:), and target health.

        Executes all PromQL queries concurrently over the shared HTTP client.
        Missing or empty individual metrics are handled gracefully and reported
        via `available=False` and the `warnings` list.
        """
        disk_usage_queries = {
            volume: build_windows_disk_usage_query(volume)
            for volume in WINDOWS_DISK_VOLUMES
        }

        (
            cpu_results,
            memory_results,
            c_disk_results,
            d_disk_results,
            disk_size_results,
            disk_free_results,
            target_results,
        ) = await asyncio.gather(
            self.query(CPU_USAGE_QUERY),
            self.query(MEMORY_USAGE_QUERY),
            self.query(disk_usage_queries["C:"]),
            self.query(disk_usage_queries["D:"]),
            self.query(WINDOWS_DISK_SIZE_QUERY),
            self.query(WINDOWS_DISK_FREE_QUERY),
            self.query(TARGET_HEALTH_QUERY),
        )

        cpu_metric = self._build_percentage_metric(
            name="CPU usage",
            promql=CPU_USAGE_QUERY,
            results=cpu_results,
        )
        memory_metric = self._build_percentage_metric(
            name="Memory usage",
            promql=MEMORY_USAGE_QUERY,
            results=memory_results,
        )

        size_by_volume = self._extract_volume_bytes(disk_size_results)
        free_by_volume = self._extract_volume_bytes(disk_free_results)
        usage_results_by_volume = {
            "C:": c_disk_results,
            "D:": d_disk_results,
        }

        disks = [
            self._build_windows_disk_reading(
                volume=volume,
                promql=disk_usage_queries[volume],
                usage_results=usage_results_by_volume[volume],
                total_bytes=size_by_volume.get(volume),
                free_bytes=free_by_volume.get(volume),
            )
            for volume in WINDOWS_DISK_VOLUMES
        ]

        primary_disk = disks[0]
        disk_metric = MetricReading(
            available=primary_disk.available,
            value=primary_disk.usage_percent,
            unit=primary_disk.unit,
            query=primary_disk.query,
            message=primary_disk.message,
        )

        targets = self._parse_target_health(target_results)

        warnings: list[str] = []
        for metric in (cpu_metric, memory_metric):
            if not metric.available and metric.message:
                warnings.append(metric.message)

        for disk in disks:
            if not disk.available and disk.message:
                warnings.append(disk.message)

        if not targets:
            warnings.append("No Prometheus scrape targets were returned by the `up` metric.")
        else:
            has_windows_target = False
            for target in targets:
                if target.job == WINDOWS_EXPORTER_JOB:
                    has_windows_target = True
                if target.status != "up":
                    warnings.append(
                        f"Prometheus target '{target.job}' ({target.instance}) is down."
                    )
            if not has_windows_target:
                warnings.append(
                    f"Expected Prometheus target '{WINDOWS_EXPORTER_JOB}' "
                    "was not returned by the `up` metric."
                )

        overall_status = "ok" if not warnings else "degraded"

        return MonitoringMetricsResponse(
            status=overall_status,
            source="prometheus",
            collected_at=datetime.now(timezone.utc),
            cpu_usage=cpu_metric,
            memory_usage=memory_metric,
            disk_usage=disk_metric,
            disks=disks,
            targets=targets,
            warnings=warnings,
        )


_monitoring_service: PrometheusMonitoringService | None = None


def get_monitoring_service() -> PrometheusMonitoringService:
    """FastAPI dependency returning a shared PrometheusMonitoringService instance."""
    global _monitoring_service
    if _monitoring_service is None:
        _monitoring_service = PrometheusMonitoringService()
    return _monitoring_service


async def close_monitoring_service() -> None:
    """Close and reset the shared monitoring service during application shutdown."""
    global _monitoring_service
    if _monitoring_service is not None:
        await _monitoring_service.aclose()
        _monitoring_service = None
