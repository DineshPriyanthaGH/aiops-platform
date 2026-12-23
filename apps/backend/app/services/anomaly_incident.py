import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.incident import Incident
from app.models.incident_evidence import IncidentEvidence
from app.schemas.incident import IncidentCreate, IncidentSeverity, IncidentStatus
from app.schemas.incident_evidence import EvidenceType, IncidentEvidenceCreate
from app.services.incident import add_incident
from app.services.incident_evidence import add_evidence
from app.services.infrastructure import DatabaseOperationError

logger = logging.getLogger(__name__)

CPU_ANOMALY_INCIDENT_TITLE = "CPU Anomaly Detected"
CPU_ANOMALY_EVIDENCE_TITLE = "Prometheus CPU Anomaly Metric"
DEFAULT_DETECTOR_NAME = "cpu_random_forest"
ACTIVE_INCIDENT_STATUSES = (
    IncidentStatus.OPEN.value,
    IncidentStatus.INVESTIGATING.value,
)


def _serialize_timestamp(value: Any) -> str | None:
    """Convert datetime values to ISO-8601 strings for JSON storage."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, str):
        return value
    return None


def _build_anomaly_evidence(
    cpu_metric: dict[str, Any],
    prediction: dict[str, Any],
    detector_name: str,
) -> IncidentEvidenceCreate:
    """Build structured Prometheus metric evidence for a detected CPU anomaly."""
    cpu_usage_percent = cpu_metric["cpu_usage_percent"]
    metric_timestamp = cpu_metric.get("metric_timestamp")
    collected_at = cpu_metric.get("collected_at")
    observed_at = metric_timestamp if isinstance(metric_timestamp, datetime) else None

    prediction_label = prediction["prediction"]
    anomaly_probability = prediction["anomaly_probability"]
    normal_probability = prediction["normal_probability"]

    return IncidentEvidenceCreate(
        evidence_type=EvidenceType.METRIC,
        title=CPU_ANOMALY_EVIDENCE_TITLE,
        description=(
            f"Prometheus reported {cpu_usage_percent}% CPU usage; "
            f"{detector_name} predicted '{prediction_label}' "
            f"(anomaly probability: {anomaly_probability})."
        ),
        source="prometheus",
        observed_at=observed_at,
        data={
            "cpu_usage_percent": cpu_usage_percent,
            "prometheus_query": cpu_metric.get("prometheus_query"),
            "instance": cpu_metric.get("instance"),
            "job": cpu_metric.get("job"),
            "metric_timestamp": _serialize_timestamp(metric_timestamp),
            "collected_at": _serialize_timestamp(collected_at),
            "prediction": prediction_label,
            "anomaly_probability": anomaly_probability,
            "normal_probability": normal_probability,
            "detector_name": detector_name,
        },
    )


def _get_active_anomaly_incident(
    db: Session,
    infrastructure_id: int,
) -> Incident | None:
    """Fetch the active CPU anomaly incident for an infrastructure, if one exists."""
    return db.scalar(
        select(Incident)
        .where(
            Incident.infrastructure_id == infrastructure_id,
            Incident.title == CPU_ANOMALY_INCIDENT_TITLE,
            Incident.status.in_(ACTIVE_INCIDENT_STATUSES),
        )
        .order_by(Incident.id.asc())
    )


def _evidence_exists(
    db: Session,
    incident_id: int,
    evidence_payload: IncidentEvidenceCreate,
) -> bool:
    """Check whether an identical metric evidence observation already exists."""
    if evidence_payload.observed_at is None or evidence_payload.source is None:
        return False

    existing_id = db.scalar(
        select(IncidentEvidence.id).where(
            IncidentEvidence.incident_id == incident_id,
            IncidentEvidence.evidence_type == evidence_payload.evidence_type.value,
            IncidentEvidence.source == evidence_payload.source,
            IncidentEvidence.title == evidence_payload.title,
            IncidentEvidence.observed_at == evidence_payload.observed_at,
        )
    )
    return existing_id is not None


def create_anomaly_incident_with_evidence(
    db: Session,
    *,
    infrastructure_id: int,
    cpu_metric: dict[str, Any],
    prediction: dict[str, Any],
    detector_name: str = DEFAULT_DETECTOR_NAME,
) -> tuple[Incident | None, bool]:
    """Find or create an active CPU anomaly incident and attach metric evidence atomically.

    Concurrency & deduplication guarantees:
    - If a concurrent request creates the active incident first, the partial unique
      index raises ``IntegrityError``; this function rolls back, reloads the winning
      active incident, and attaches the evidence to it.
    - If evidence for the same incident and Prometheus observation timestamp already
      exists (either pre-check or concurrent ``IntegrityError``), duplicate insertion
      is skipped cleanly.

    Returns ``(incident, incident_created)``, or ``(None, False)`` when the target
    infrastructure does not exist.
    """
    evidence_payload = _build_anomaly_evidence(
        cpu_metric=cpu_metric,
        prediction=prediction,
        detector_name=detector_name,
    )

    try:
        incident = _get_active_anomaly_incident(db, infrastructure_id)
        incident_created = False

        if incident is None:
            cpu_usage = cpu_metric["cpu_usage_percent"]
            incident_data = IncidentCreate(
                infrastructure_id=infrastructure_id,
                title=CPU_ANOMALY_INCIDENT_TITLE,
                description=(
                    f"Random Forest detected abnormal CPU usage. "
                    f"Current CPU usage: {cpu_usage}%."
                ),
                severity=IncidentSeverity.HIGH,
            )

            try:
                incident = add_incident(db, incident_data)
            except IntegrityError:
                db.rollback()
                incident = _get_active_anomaly_incident(db, infrastructure_id)
                if incident is None:
                    raise
                logger.info(
                    "Recovered from concurrent active incident creation for "
                    "infrastructure_id=%s; reusing incident_id=%s",
                    infrastructure_id,
                    incident.id,
                )
            else:
                if incident is None:
                    db.rollback()
                    return None, False
                incident_created = True

        if not incident_created and _evidence_exists(db, incident.id, evidence_payload):
            logger.info(
                "Skipping duplicate CPU anomaly evidence for incident_id=%s "
                "observed_at=%s",
                incident.id,
                evidence_payload.observed_at,
            )
            return incident, False

        try:
            with db.begin_nested():
                evidence = add_evidence(db, incident.id, evidence_payload)
                if evidence is None:
                    raise DatabaseOperationError(
                        "Failed to attach anomaly evidence to incident."
                    )
        except IntegrityError:
            if not incident_created:
                db.rollback()
                incident = _get_active_anomaly_incident(db, infrastructure_id)
                if incident is None or not _evidence_exists(
                    db, incident.id, evidence_payload
                ):
                    raise
            elif not _evidence_exists(db, incident.id, evidence_payload):
                raise
            logger.info(
                "Recovered from concurrent duplicate evidence insert for "
                "incident_id=%s observed_at=%s",
                incident.id,
                evidence_payload.observed_at,
            )

        db.commit()
        db.refresh(incident)

        logger.info(
            "Recorded CPU anomaly evidence for incident_id=%s infrastructure_id=%s created=%s",
            incident.id,
            infrastructure_id,
            incident_created,
        )
        return incident, incident_created

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception(
            "Database error while recording anomaly incident and evidence "
            "for infrastructure_id=%s",
            infrastructure_id,
        )
        raise DatabaseOperationError(
            "Failed to record anomaly incident and evidence."
        ) from exc
    except Exception:
        db.rollback()
        raise
