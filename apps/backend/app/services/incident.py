import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.incident import Incident
from app.models.infrastructure import Infrastructure
from app.schemas.incident import (
    IncidentCreate,
    IncidentSeverity,
    IncidentStatusUpdate,
    IncidentUpdate,
)
from app.services.infrastructure import DatabaseOperationError

logger = logging.getLogger(__name__)


def get_incidents(
    db: Session,
    skip: int = 0,
    limit: int = 100,
    status: str | None = None,
    severity: str | None = None,
) -> list[Incident]:
    """Retrieve incident records with pagination, optional filtering, and ID ordering."""
    statement = select(Incident)

    if status is not None:
        statement = statement.where(Incident.status == status)

    if severity is not None:
        statement = statement.where(Incident.severity == severity)

    statement = (
        statement
        .order_by(Incident.id.asc())
        .offset(skip)
        .limit(limit)
    )

    try:
        return list(db.scalars(statement).all())
    except SQLAlchemyError as exc:
        logger.exception("Failed to list incidents")
        raise DatabaseOperationError("Failed to retrieve incidents.") from exc


def get_incident_by_id(db: Session, incident_id: int) -> Incident | None:
    """Retrieve a single incident record by primary key."""
    try:
        return db.get(Incident, incident_id)
    except SQLAlchemyError as exc:
        logger.exception("Failed to retrieve incident id=%s", incident_id)
        raise DatabaseOperationError("Failed to retrieve incident.") from exc

def add_incident(
    db: Session,
    data: IncidentCreate,
) -> Incident | None:
    """Add an incident without committing; caller manages the transaction."""

    infrastructure = db.get(
        Infrastructure,
        data.infrastructure_id,
    )

    if infrastructure is None:
        return None

    payload = data.model_dump()

    if isinstance(payload.get("severity"), IncidentSeverity):
        payload["severity"] = payload["severity"].value

    incident = Incident(**payload)

    db.add(incident)
    db.flush()

    return incident

def create_incident(db: Session, data: IncidentCreate) -> Incident | None:
    """Create a new incident if the referenced infrastructure exists; otherwise return None."""
    try:
        infrastructure = db.get(
            Infrastructure,
            data.infrastructure_id,
        )

        if infrastructure is None:
            return None

        payload = data.model_dump()
        if isinstance(payload.get("severity"), IncidentSeverity):
            payload["severity"] = payload["severity"].value

        incident = Incident(**payload)

        db.add(incident)
        db.commit()
        db.refresh(incident)

        return incident

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to create incident")
        raise DatabaseOperationError("Failed to create incident.") from exc


def update_incident(
    db: Session,
    incident: Incident,
    data: IncidentUpdate,
) -> Incident:
    """Update mutable details of an existing incident."""
    try:
        updates = data.model_dump(exclude_unset=True)

        for key, value in updates.items():
            if key in ("title", "severity") and value is None:
                continue
            if isinstance(value, IncidentSeverity):
                value = value.value
            setattr(incident, key, value)

        db.commit()
        db.refresh(incident)

        return incident

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to update incident id=%s", incident.id)
        raise DatabaseOperationError("Failed to update incident.") from exc


def update_incident_status(
    db: Session,
    incident: Incident,
    data: IncidentStatusUpdate,
) -> Incident:
    """Update only the lifecycle status of an existing incident."""
    try:
        incident.status = data.status.value

        db.commit()
        db.refresh(incident)

        return incident

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to update status for incident id=%s", incident.id)
        raise DatabaseOperationError("Failed to update incident status.") from exc


def delete_incident(db: Session, incident: Incident) -> None:
    """Delete an existing incident record."""
    try:
        db.delete(incident)
        db.commit()

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to delete incident id=%s", incident.id)
        raise DatabaseOperationError("Failed to delete incident.") from exc
