from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.incident import router as incident_router
from app.api.incident_evidence import router as incident_evidence_router
from app.api.infrastructure import router as infrastructure_router
from app.api.monitoring import router as monitoring_router
from app.services.monitoring import close_monitoring_service
from app.api.anomaly_detection import router as anomaly_detection_router
from app.services.anomaly_detection import (
    AnomalyDetectionError,
    cpu_anomaly_service,
)

import logging

logger = logging.getLogger(__name__)

tags_metadata = [
    {
        "name": "System",
        "description": "Service status and health check endpoints.",
    },
    {
        "name": "Infrastructure",
        "description": (
            "Manage cloud and on-premise server inventory for the AIOps platform, "
            "including registration, filtering, lifecycle status updates, and removal."
        ),
    },
    {
        "name": "Incident Management",
        "description": (
            "Create, query, update, transition status, and delete operational incidents "
            "associated with managed infrastructure."
        ),
    },
    {
        "name": "Incident Evidence Management",
        "description": (
            "Attach, query, update, and remove structured operational evidence "
            "(metrics, logs, events, traces, snapshots) linked to incidents."
        ),
    },
    {
        "name": "Monitoring",
        "description": (
            "Query live infrastructure metrics and scrape target health from Prometheus."
        ),
    },
    {
    "name": "Anomaly Detection",
    "description": (
        "Detect infrastructure anomalies using machine learning "
        "and automatically create operational incidents."
    ),
},
]

@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Manage shared resources across the application lifecycle."""

    try:
        cpu_anomaly_service.load_model()
        yield
    except AnomalyDetectionError:
        logger.exception("Failed to initialize ML anomaly detection model.")
        raise
    finally:
        await close_monitoring_service()


app = FastAPI(
    title="AIOps Platform API",
    description="Intelligent Cloud Operations and Automated Incident Management Platform",
    version="1.0.0",
    openapi_tags=tags_metadata,
    lifespan=lifespan,
)


@app.get(
    "/",
    tags=["System"],
    summary="API root",
    description="Returns basic service metadata and running status.",
)
async def root() -> dict[str, str]:
    return {
        "message": "Welcome to AIOps Platform",
        "status": "running",
        "version": "1.0.0",
    }


@app.get(
    "/health",
    tags=["System"],
    summary="Health check",
    description="Returns service health status for monitoring and readiness probes.",
)
async def health_check() -> dict[str, str]:
    return {
        "status": "healthy",
        "service": "AIOps Backend",
    }


app.include_router(infrastructure_router)
app.include_router(incident_router)
app.include_router(incident_evidence_router)
app.include_router(monitoring_router)
app.include_router(anomaly_detection_router)
