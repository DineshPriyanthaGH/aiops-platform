from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.infrastructure import Infrastructure
from app.schemas.infrastructure import (
    InfrastructureCreate,
    InfrastructureResponse,
    InfrastructureStatusUpdate,
    InfrastructureUpdate,
)
from app.services import infrastructure as infrastructure_service
from app.services.infrastructure import DatabaseOperationError

router = APIRouter(
    prefix="/infrastructure",
    tags=["Infrastructure"],
)

NOT_FOUND_RESPONSE = {
    404: {
        "description": "Infrastructure server not found.",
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


def _get_existing_or_404(db: Session, infrastructure_id: int) -> Infrastructure:
    try:
        record = infrastructure_service.get_infrastructure_by_id(db, infrastructure_id)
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
    response_model=list[InfrastructureResponse],
    summary="List infrastructure servers",
    description=(
        "Retrieve managed infrastructure records ordered by ID with optional "
        "pagination (`skip`, `limit`) and filtering by `environment` and `status`."
    ),
    responses=INTERNAL_ERROR_RESPONSE,
)
def get_infrastructure_list(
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
    environment: str | None = Query(
        default=None,
        max_length=50,
        description="Optional filter by deployment environment (e.g., production).",
    ),
    status_filter: str | None = Query(
        default=None,
        alias="status",
        max_length=30,
        description="Optional filter by server status (e.g., registered, active).",
    ),
    db: Session = Depends(get_db),
) -> list[Infrastructure]:
    try:
        return infrastructure_service.list_infrastructure(
            db,
            skip=skip,
            limit=limit,
            environment=environment,
            status=status_filter,
        )
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc


@router.get(
    "/{infrastructure_id}",
    response_model=InfrastructureResponse,
    summary="Get an infrastructure server by ID",
    description="Retrieve a single infrastructure server record by its unique ID.",
    responses={**NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def get_infrastructure_by_id(
    infrastructure_id: int,
    db: Session = Depends(get_db),
) -> Infrastructure:
    return _get_existing_or_404(db, infrastructure_id)


@router.post(
    "",
    response_model=InfrastructureResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new infrastructure server",
    description="Validate and register a new infrastructure server in the AIOps inventory.",
    responses=INTERNAL_ERROR_RESPONSE,
)
def create_infrastructure(
    payload: InfrastructureCreate,
    db: Session = Depends(get_db),
) -> Infrastructure:
    try:
        return infrastructure_service.create_infrastructure(db, payload)
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc


@router.put(
    "/{infrastructure_id}",
    response_model=InfrastructureResponse,
    summary="Update an infrastructure server",
    description="Update the details of an existing infrastructure server record.",
    responses={**NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def update_infrastructure(
    infrastructure_id: int,
    payload: InfrastructureUpdate,
    db: Session = Depends(get_db),
) -> Infrastructure:
    record = _get_existing_or_404(db, infrastructure_id)
    try:
        return infrastructure_service.update_infrastructure(db, record, payload)
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc


@router.patch(
    "/{infrastructure_id}/status",
    response_model=InfrastructureResponse,
    summary="Update infrastructure server status",
    description=(
        "Update only the operational status of an existing infrastructure server. "
        "Allowed values: `registered`, `active`, `inactive`, `degraded`, "
        "`maintenance`, `offline`, `decommissioned`."
    ),
    responses={**NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def patch_infrastructure_status(
    infrastructure_id: int,
    payload: InfrastructureStatusUpdate,
    db: Session = Depends(get_db),
) -> Infrastructure:
    record = _get_existing_or_404(db, infrastructure_id)
    try:
        return infrastructure_service.update_infrastructure_status(db, record, payload)
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc


@router.delete(
    "/{infrastructure_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an infrastructure server",
    description="Permanently remove an infrastructure server record from the inventory.",
    responses={**NOT_FOUND_RESPONSE, **INTERNAL_ERROR_RESPONSE},
)
def delete_infrastructure(
    infrastructure_id: int,
    db: Session = Depends(get_db),
) -> Response:
    record = _get_existing_or_404(db, infrastructure_id)
    try:
        infrastructure_service.delete_infrastructure(db, record)
    except DatabaseOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal database error occurred.",
        ) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
