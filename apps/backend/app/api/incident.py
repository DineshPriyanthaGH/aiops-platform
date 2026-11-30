from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.incident import Incident
from app.schemas.incident import (
    IncidentCreate,
    IncidentResponse,
    IncidentSeverity,
    IncidentStatus,
    IncidentStatusUpdate,
    IncidentUpdate,
)
from app.services import incident as incident_service
from app.services.infrastructure import DatabaseOperationError

router = APIRouter(
    prefix="/incidents",
    tags=["Incident Management"],
)

NOT_FOUND_RESPONSE = {
    404: {
        "description": "Incident not found.",
        "content": {
            "application/json": {
                "example": {"detail": "Incident not found"}
            }
        },
    }
}

INFRASTRUCTURE_NOT_FOUND_RESPONSE = {
    404: {
        "description": "Referenced infrastructure server not found.",
        "content": {
            "application/json": {
                "example": {"detail": "Infrastructure not found"}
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


def _get_existing_or_404(db: Session, incident_id: int) -> Incident:
    try:
        record = incident_service.get_incident_by_id(db, incident_id)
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


@router.post(
    "",
    response_model=IncidentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new incident",
    description=(
        "Create a new incident linked to an existing infrastructure server. "
        "Returns HTTP 404 if the referenced infrastructure ID does not exist."
    ),
    responses={**INFRASTRUCTURE_NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def create_incident(
    payload: IncidentCreate,
    db: Session = Depends(get_db),
) -> Incident:
    try:
        record = incident_service.create_incident(db, payload)
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Infrastructure not found",
        )
    return record


@router.get(
    "",
    response_model=list[IncidentResponse],
    summary="List incidents",
    description=(
        "Retrieve incidents ordered by ID with optional pagination (`skip`, `limit`) "
        "and filtering by `status` and `severity`."
    ),
    responses=INTERNAL_ERROR_RESPONSE,
)
def list_incidents(
    skip: int = Query(
        default=0,
        ge=0,
        description="Number of records to skip for pagination.",
    ),
    limit: int = Query(
        default=100,
        ge=1,
        le=500,
        description="Maximum number of records to return (1-500).",
    ),
    status_filter: IncidentStatus | None = Query(
        default=None,
        alias="status",
        description="Optional filter by incident status (open, investigating, resolved, closed).",
    ),
    severity: IncidentSeverity | None = Query(
        default=None,
        description="Optional filter by incident severity (low, medium, high, critical).",
    ),
    db: Session = Depends(get_db),
) -> list[Incident]:
    try:
        return incident_service.get_incidents(
            db,
            skip=skip,
            limit=limit,
            status=status_filter.value if status_filter is not None else None,
            severity=severity.value if severity is not None else None,
        )
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc


@router.get(
    "/{incident_id}",
    response_model=IncidentResponse,
    summary="Get an incident by ID",
    description="Retrieve a single incident record by its unique ID.",
    responses={**NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def get_incident_by_id(
    incident_id: int,
    db: Session = Depends(get_db),
) -> Incident:
    return _get_existing_or_404(db, incident_id)


@router.put(
    "/{incident_id}",
    response_model=IncidentResponse,
    summary="Update incident details",
    description="Update an existing incident's title, description, and/or severity.",
    responses={**NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def update_incident(
    incident_id: int,
    payload: IncidentUpdate,
    db: Session = Depends(get_db),
) -> Incident:
    record = _get_existing_or_404(db, incident_id)
    try:
        return incident_service.update_incident(db, record, payload)
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc


@router.patch(
    "/{incident_id}/status",
    response_model=IncidentResponse,
    summary="Update incident status",
    description=(
        "Update only the operational status of an existing incident. "
        "Supported values: `open`, `investigating`, `resolved`, `closed`."
    ),
    responses={**NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def patch_incident_status(
    incident_id: int,
    payload: IncidentStatusUpdate,
    db: Session = Depends(get_db),
) -> Incident:
    record = _get_existing_or_404(db, incident_id)
    try:
        return incident_service.update_incident_status(db, record, payload)
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc


@router.delete(
    "/{incident_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an incident",
    description="Permanently delete an incident record by its unique ID.",
    responses={**NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def delete_incident(
    incident_id: int,
    db: Session = Depends(get_db),
) -> Response:
    record = _get_existing_or_404(db, incident_id)
    try:
        incident_service.delete_incident(db, record)
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
