import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.incident import Incident
from app.schemas.anomaly_detection import (
    AnomalyDetectionRequest,
    AnomalyDetectionResponse,
)
from app.schemas.incident import IncidentCreate, IncidentSeverity
from app.services.anomaly_detection import (
    AnomalyDetectionError,
    cpu_anomaly_service,
)
from app.services.incident import create_incident
from app.services.infrastructure import DatabaseOperationError
from app.services.monitoring import (
    PrometheusAPIError,
    PrometheusConnectionError,
    PrometheusHTTPError,
    PrometheusMonitoringService,
    get_monitoring_service,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/anomaly",
    tags=["Anomaly Detection"],
)

INCIDENT_TITLE = "CPU Anomaly Detected"


@router.post(
    "/detect",
    response_model=AnomalyDetectionResponse,
    summary="Detect CPU anomalies using machine learning",
)
async def detect_cpu_anomaly(
    request: AnomalyDetectionRequest,
    db: Session = Depends(get_db),
    monitoring_service: PrometheusMonitoringService = Depends(
        get_monitoring_service
    ),
) -> AnomalyDetectionResponse:

    try:
        # 1. Retrieve live CPU metrics from Prometheus
        cpu_metric = await cpu_anomaly_service.get_live_cpu_usage(
            monitoring_service
        )

        cpu_usage = cpu_metric["cpu_usage_percent"]

        # 2. Run ML prediction
        prediction = cpu_anomaly_service.predict(cpu_usage)

        incident_created = False
        incident_id = None
        # 3. Create an incident if an anomaly is detected
        if prediction["prediction"] == "anomaly":

            existing_incident = db.scalar(
                select(Incident).where(
                    Incident.infrastructure_id == request.infrastructure_id,
                    Incident.title == INCIDENT_TITLE,
                    Incident.status.in_(["open", "investigating"]),
                )
            )

            if existing_incident:
                incident_id = existing_incident.id
                message = "CPU anomaly detected. An active incident already exists."

            else:
                incident = create_incident(
                    db,
                    IncidentCreate(
                        infrastructure_id=request.infrastructure_id,
                        title=INCIDENT_TITLE,
                        description=(
                            f"Random Forest detected abnormal CPU usage. "
                            f"Current CPU usage: {cpu_usage}%."
                        ),
                        severity=IncidentSeverity.HIGH,
                    ),
                )

                if incident is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Infrastructure not found.",
                    )

                incident_created = True
                incident_id = incident.id
                message = "CPU anomaly detected. Incident created."

        else:
            message = "No CPU anomaly detected."

        # 4. Return detection result
        return AnomalyDetectionResponse(
            infrastructure_id=request.infrastructure_id,
            cpu_usage_percent=cpu_usage,
            prediction=prediction["prediction"],
            anomaly_probability=prediction["anomaly_probability"],
            normal_probability=prediction["normal_probability"],
            incident_created=incident_created,
            incident_id=incident_id,
            message=message,
            detected_at=datetime.now(timezone.utc),
        )

    except HTTPException:
        raise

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

    except AnomalyDetectionError as exc:
        logger.exception("Anomaly detection failed.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc