import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.incident import Incident
from app.models.incident_evidence import IncidentEvidence
from app.schemas.incident_evidence import (
    EvidenceType,
    IncidentEvidenceCreate,
    IncidentEvidenceUpdate,
)
from app.services.infrastructure import DatabaseOperationError

logger = logging.getLogger(__name__)

def add_evidence(
    db: Session,
    incident_id: int,
    data: IncidentEvidenceCreate,
) -> IncidentEvidence | None:
    """Add evidence without committing; caller manages the transaction."""

    incident = db.get(Incident, incident_id)

    if incident is None:
        return None

    payload = data.model_dump()

    if isinstance(payload.get("evidence_type"), EvidenceType):
        payload["evidence_type"] = payload["evidence_type"].value

    evidence = IncidentEvidence(
        incident_id=incident_id,
        **payload,
    )

    db.add(evidence)
    db.flush()

    return evidence

def create_evidence(
    db: Session,
    incident_id: int,
    data: IncidentEvidenceCreate,
) -> IncidentEvidence | None:
    """Create evidence for an existing incident; returns None if the incident does not exist."""
    try:
        incident = db.get(Incident, incident_id)
        if incident is None:
            return None

        payload = data.model_dump()
        if isinstance(payload.get("evidence_type"), EvidenceType):
            payload["evidence_type"] = payload["evidence_type"].value

        evidence = IncidentEvidence(
            incident_id=incident_id,
            **payload,
        )

        db.add(evidence)
        db.commit()
        db.refresh(evidence)
        return evidence

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to create evidence for incident id=%s", incident_id)
        raise DatabaseOperationError("Failed to create incident evidence.") from exc


def get_evidence_by_id(
    db: Session,
    evidence_id: int,
) -> IncidentEvidence | None:
    """Retrieve a single evidence record by primary key."""
    try:
        return db.get(IncidentEvidence, evidence_id)
    except SQLAlchemyError as exc:
        logger.exception("Failed to retrieve evidence id=%s", evidence_id)
        raise DatabaseOperationError("Failed to retrieve incident evidence.") from exc


def get_evidence_by_incident(
    db: Session,
    incident_id: int,
    *,
    skip: int = 0,
    limit: int = 100,
) -> list[IncidentEvidence] | None:
    """List evidence for an existing incident ordered by ID; returns None if incident is missing."""
    try:
        incident = db.get(Incident, incident_id)
        if incident is None:
            return None

        statement = (
            select(IncidentEvidence)
            .where(IncidentEvidence.incident_id == incident_id)
            .order_by(IncidentEvidence.id.asc())
            .offset(skip)
            .limit(limit)
        )
        return list(db.scalars(statement).all())

    except SQLAlchemyError as exc:
        logger.exception("Failed to list evidence for incident id=%s", incident_id)
        raise DatabaseOperationError("Failed to retrieve incident evidence.") from exc


def update_evidence(
    db: Session,
    evidence: IncidentEvidence,
    data: IncidentEvidenceUpdate,
) -> IncidentEvidence:
    """Partially update an existing evidence record, preserving omitted fields."""
    try:
        updates = data.model_dump(exclude_unset=True)

        for key, value in updates.items():
            if key in ("evidence_type", "title") and value is None:
                continue
            if isinstance(value, EvidenceType):
                value = value.value
            setattr(evidence, key, value)

        db.commit()
        db.refresh(evidence)
        return evidence

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to update evidence id=%s", evidence.id)
        raise DatabaseOperationError("Failed to update incident evidence.") from exc


def delete_evidence(
    db: Session,
    evidence: IncidentEvidence,
) -> None:
    """Delete an existing evidence record."""
    try:
        db.delete(evidence)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to delete evidence id=%s", evidence.id)
        raise DatabaseOperationError("Failed to delete incident evidence.") from exc
