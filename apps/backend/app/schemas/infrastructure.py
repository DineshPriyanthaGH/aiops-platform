from datetime import datetime
from enum import Enum
import ipaddress

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InfrastructureStatus(str, Enum):
    """Allowed lifecycle status values for managed infrastructure servers."""

    REGISTERED = "registered"
    ACTIVE = "active"
    INACTIVE = "inactive"
    DEGRADED = "degraded"
    MAINTENANCE = "maintenance"
    OFFLINE = "offline"
    DECOMMISSIONED = "decommissioned"


def _validate_optional_ip(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        ipaddress.ip_address(cleaned)
    except ValueError as exc:
        raise ValueError("Invalid IPv4 or IPv6 address.") from exc
    return cleaned


def _validate_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class InfrastructureBase(BaseModel):
    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Unique or descriptive hostname/name of the infrastructure server.",
        examples=["prod-api-01"],
    )
    ip_address: str | None = Field(
        default=None,
        max_length=45,
        description="IPv4 or IPv6 address of the infrastructure server.",
        examples=["10.0.1.15"],
    )
    environment: str | None = Field(
        default=None,
        max_length=50,
        description="Deployment environment (e.g., production, staging, development).",
        examples=["production"],
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Server name must not be empty or whitespace.")
        return cleaned

    @field_validator("ip_address")
    @classmethod
    def validate_ip_address(cls, value: str | None) -> str | None:
        return _validate_optional_ip(value)

    @field_validator("environment")
    @classmethod
    def validate_environment(cls, value: str | None) -> str | None:
        return _validate_optional_text(value)


class InfrastructureCreate(InfrastructureBase):
    """Request payload for registering a new infrastructure server."""

    status: InfrastructureStatus = Field(
        default=InfrastructureStatus.REGISTERED,
        description="Initial lifecycle status of the server.",
        examples=[InfrastructureStatus.REGISTERED.value],
    )


class InfrastructureUpdate(InfrastructureBase):
    """Request payload for updating an existing infrastructure server."""

    status: InfrastructureStatus | None = Field(
        default=None,
        description="Optional updated lifecycle status. Preserves existing status when omitted.",
        examples=[InfrastructureStatus.ACTIVE.value],
    )


class InfrastructureStatusUpdate(BaseModel):
    """Request payload for updating only the status of an infrastructure server."""

    status: InfrastructureStatus = Field(
        ...,
        description="New lifecycle status for the infrastructure server.",
        examples=[InfrastructureStatus.MAINTENANCE.value],
    )


class InfrastructureResponse(BaseModel):
    """Response representation of an infrastructure server record."""

    id: int = Field(..., description="Unique identifier of the infrastructure server.")
    name: str = Field(..., description="Name of the infrastructure server.")
    ip_address: str | None = Field(
        default=None,
        description="IPv4 or IPv6 address of the infrastructure server.",
    )
    environment: str | None = Field(
        default=None,
        description="Deployment environment of the server.",
    )
    status: str | None = Field(
        default=None,
        description="Current lifecycle status of the server.",
    )
    created_at: datetime = Field(
        ...,
        description="Timestamp when the server record was created.",
    )

    model_config = ConfigDict(from_attributes=True)
