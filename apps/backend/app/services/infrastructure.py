import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.infrastructure import Infrastructure
from app.schemas.infrastructure import (
    InfrastructureCreate,
    InfrastructureStatus,
    InfrastructureStatusUpdate,
    InfrastructureUpdate,
)

logger = logging.getLogger(__name__)


class DatabaseOperationError(Exception):
    """Raised when a database query or transaction fails."""


def list_infrastructure(
    db: Session,
    *,
    skip: int = 0,
    limit: int = 100,
    environment: str | None = None,
    status: str | None = None,
) -> list[Infrastructure]:
    """Retrieve infrastructure records with pagination, optional filtering, and ID ordering."""
    stmt = select(Infrastructure)

    if environment is not None:
        stmt = stmt.where(Infrastructure.environment == environment)
    if status is not None:
        stmt = stmt.where(Infrastructure.status == status)

    stmt = stmt.order_by(Infrastructure.id.asc()).offset(skip).limit(limit)

    try:
        return list(db.scalars(stmt).all())
    except SQLAlchemyError as exc:
        logger.exception("Failed to list infrastructure records.")
        raise DatabaseOperationError("Failed to retrieve infrastructure records.") from exc


def get_infrastructure_by_id(
    db: Session,
    infrastructure_id: int,
) -> Infrastructure | None:
    """Retrieve a single infrastructure record by primary key."""
    try:
        return db.get(Infrastructure, infrastructure_id)
    except SQLAlchemyError as exc:
        logger.exception("Failed to retrieve infrastructure record id=%s.", infrastructure_id)
        raise DatabaseOperationError("Failed to retrieve infrastructure record.") from exc


def create_infrastructure(
    db: Session,
    payload: InfrastructureCreate,
) -> Infrastructure:
    """Create and persist a new infrastructure record."""
    record = Infrastructure(
        name=payload.name,
        ip_address=payload.ip_address,
        environment=payload.environment,
        status=payload.status.value,
    )

    try:
        db.add(record)
        db.commit()
        db.refresh(record)
        return record
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to create infrastructure record name=%s.", payload.name)
        raise DatabaseOperationError("Failed to create infrastructure record.") from exc


def update_infrastructure(
    db: Session,
    record: Infrastructure,
    payload: InfrastructureUpdate,
) -> Infrastructure:
    """Update an existing infrastructure record's details."""
    record.name = payload.name
    record.ip_address = payload.ip_address
    record.environment = payload.environment
    if payload.status is not None:
        record.status = payload.status.value

    try:
        db.commit()
        db.refresh(record)
        return record
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to update infrastructure record id=%s.", record.id)
        raise DatabaseOperationError("Failed to update infrastructure record.") from exc


def update_infrastructure_status(
    db: Session,
    record: Infrastructure,
    payload: InfrastructureStatusUpdate,
) -> Infrastructure:
    """Update only the status field of an existing infrastructure record."""
    record.status = InfrastructureStatus(payload.status).value

    try:
        db.commit()
        db.refresh(record)
        return record
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to update status for infrastructure record id=%s.", record.id)
        raise DatabaseOperationError("Failed to update infrastructure status.") from exc


def delete_infrastructure(
    db: Session,
    record: Infrastructure,
) -> None:
    """Delete an existing infrastructure record."""
    try:
        db.delete(record)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to delete infrastructure record id=%s.", record.id)
        raise DatabaseOperationError("Failed to delete infrastructure record.") from exc
