from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.incident_evidence import IncidentEvidence
from app.schemas.incident_evidence import (
    IncidentEvidenceCreate,
    IncidentEvidenceResponse,
    IncidentEvidenceUpdate,
)
from app.services import incident_evidence as evidence_service
from app.services.infrastructure import DatabaseOperationError

router = APIRouter(tags=["Incident Evidence Management"])

INCIDENT_NOT_FOUND_RESPONSE = {
    404: {
        "description": "Incident not found.",
        "content": {
            "application/json": {
                "example": {"detail": "Incident not found"}
            }
        },
    }
}

EVIDENCE_NOT_FOUND_RESPONSE = {
    404: {
        "description": "Evidence not found.",
        "content": {
            "application/json": {
                "example": {"detail": "Evidence not found"}
            }
        },
    }
}

INTERNAL_ERROR_RESPONSE = {
    500: {
        "description": "Internal database error.",
        "content": {
            "application/json": {
                "example": {"detail": "An internal database error occurred."}
            }
        },
    }
}


def _get_existing_evidence_or_404(db: Session, evidence_id: int) -> IncidentEvidence:
    try:
        record = evidence_service.get_evidence_by_id(db, evidence_id)
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence not found",
        )
    return record


@router.post(
    "/incidents/{incident_id}/evidence",
    response_model=IncidentEvidenceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create evidence for an incident",
    description=(
        "Attach a new structured evidence item (metric, log, event, trace, snapshot, or other) "
        "to an existing incident. Returns HTTP 404 if the incident does not exist."
    ),
    responses={**INCIDENT_NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def create_incident_evidence(
    incident_id: int,
    payload: IncidentEvidenceCreate,
    db: Session = Depends(get_db),
) -> IncidentEvidence:
    try:
        record = evidence_service.create_evidence(db, incident_id, payload)
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        )
    return record


@router.get(
    "/incidents/{incident_id}/evidence",
    response_model=list[IncidentEvidenceResponse],
    summary="List evidence for an incident",
    description=(
        "Retrieve evidence records belonging to a specific incident, ordered by ID ascending "
        "with pagination (`skip`, `limit`). Returns HTTP 404 if the incident does not exist."
    ),
    responses={**INCIDENT_NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def list_incident_evidence(
    incident_id: int,
    skip: int = Query(
        default=0,
        ge=0,
        description="Number of evidence records to skip for pagination.",
    ),
    limit: int = Query(
        default=100,
        ge=1,
        le=500,
        description="Maximum number of evidence records to return (1-500).",
    ),
    db: Session = Depends(get_db),
) -> list[IncidentEvidence]:
    try:
        records = evidence_service.get_evidence_by_incident(
            db,
            incident_id,
            skip=skip,
            limit=limit,
        )
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc

    if records is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        )
    return records


@router.get(
    "/evidence/{evidence_id}",
    response_model=IncidentEvidenceResponse,
    summary="Retrieve evidence by ID",
    description="Retrieve a single incident evidence record by its unique ID.",
    responses={**EVIDENCE_NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def get_evidence_by_id(
    evidence_id: int,
    db: Session = Depends(get_db),
) -> IncidentEvidence:
    return _get_existing_evidence_or_404(db, evidence_id)


@router.put(
    "/evidence/{evidence_id}",
    response_model=IncidentEvidenceResponse,
    summary="Update evidence",
    description="Partially update an existing incident evidence record, preserving omitted fields.",
    responses={**EVIDENCE_NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def update_evidence(
    evidence_id: int,
    payload: IncidentEvidenceUpdate,
    db: Session = Depends(get_db),
) -> IncidentEvidence:
    record = _get_existing_evidence_or_404(db, evidence_id)
    try:
        return evidence_service.update_evidence(db, record, payload)
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc


@router.delete(
    "/evidence/{evidence_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete evidence",
    description="Permanently delete an incident evidence record by its unique ID.",
    responses={**EVIDENCE_NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def delete_evidence(
    evidence_id: int,
    db: Session = Depends(get_db),
) -> Response:
    record = _get_existing_evidence_or_404(db, evidence_id)
    try:
        evidence_service.delete_evidence(db, record)
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
