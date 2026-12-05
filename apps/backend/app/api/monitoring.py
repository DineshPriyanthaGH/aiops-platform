from fastapi import APIRouter, Depends, HTTPException, status

from app.schemas.monitoring import MonitoringMetricsResponse
from app.services.monitoring import (
    PrometheusAPIError,
    PrometheusConnectionError,
    PrometheusHTTPError,
    PrometheusMonitoringService,
    get_monitoring_service,
)

router = APIRouter(
    prefix="/monitoring",
    tags=["Monitoring"],
)

PROMETHEUS_UNAVAILABLE_RESPONSE = {
    503: {
        "description": "Prometheus monitoring server is unreachable or timed out.",
        "content": {
            "application/json": {
                "example": {"detail": "Unable to connect to Prometheus monitoring server."}
            }
        },
    }
}

PROMETHEUS_GATEWAY_ERROR_RESPONSE = {
    502: {
        "description": "Prometheus returned an HTTP error or invalid API response.",
        "content": {
            "application/json": {
                "example": {"detail": "Prometheus returned HTTP status 500."}
            }
        },
    }
}


@router.get(
    "/metrics",
    response_model=MonitoringMetricsResponse,
    summary="Get infrastructure metrics from Prometheus",
    description=(
        "Query Prometheus for current CPU and memory usage (Node Exporter), "
        "Windows C: and D: logical disk usage (Windows Exporter), "
        "and scrape target health across Prometheus, Node Exporter, and Windows Exporter."
    ),
    responses={
        **PROMETHEUS_GATEWAY_ERROR_RESPONSE,
        **PROMETHEUS_UNAVAILABLE_RESPONSE,
    },
)
async def get_monitoring_metrics(
    monitoring_service: PrometheusMonitoringService = Depends(get_monitoring_service),
) -> MonitoringMetricsResponse:
    """Retrieve live infrastructure metrics from Prometheus."""
    try:
        return await monitoring_service.get_infrastructure_metrics()
    except PrometheusConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except (PrometheusHTTPError, PrometheusAPIError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
