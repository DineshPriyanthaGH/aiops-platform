from fastapi import FastAPI

from app.api.incident import router as incident_router
from app.api.incident_evidence import router as incident_evidence_router
from app.api.infrastructure import router as infrastructure_router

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
]

app = FastAPI(
    title="AIOps Platform API",
    description="Intelligent Cloud Operations and Automated Incident Management Platform",
    version="1.0.0",
    openapi_tags=tags_metadata,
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
