from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EvidenceType(str, Enum):
    """Supported categories of operational evidence attached to an incident."""

    METRIC = "metric"
    LOG = "log"
    EVENT = "event"
    TRACE = "trace"
    SNAPSHOT = "snapshot"
    OTHER = "other"


def _validate_title(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Evidence title must not be empty or whitespace.")
    return cleaned


def _validate_source(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _validate_timezone_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("observed_at must be a timezone-aware datetime.")
    return value


class IncidentEvidenceCreate(BaseModel):
    """Request payload for creating evidence attached to an incident."""

    evidence_type: EvidenceType = Field(
        ...,
        description="Category of evidence (metric, log, event, trace, snapshot, other).",
        examples=[EvidenceType.METRIC.value],
    )
    title: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Short descriptive title of the evidence item.",
        examples=["CPU spike on prod-api-01"],
    )
    description: str | None = Field(
        default=None,
        description="Optional detailed narrative or context for the evidence.",
        examples=["CPU utilization remained above 95% for 10 minutes."],
    )
    source: str | None = Field(
        default=None,
        max_length=100,
        description="Originating telemetry or monitoring system (e.g., prometheus, loki).",
        examples=["prometheus"],
    )
    observed_at: datetime | None = Field(
        default=None,
        description="Timezone-aware timestamp when the evidence was observed.",
        examples=["2026-11-30T10:15:00Z"],
    )
    data: dict[str, Any] | None = Field(
        default=None,
        description="Structured JSON payload containing raw or summarized evidence data.",
        examples=[{"cpu_percent": 97.4, "host": "prod-api-01"}],
    )

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _validate_title(value)

    @field_validator("source")
    @classmethod
    def validate_source(cls, value: str | None) -> str | None:
        return _validate_source(value)

    @field_validator("observed_at")
    @classmethod
    def validate_observed_at(cls, value: datetime | None) -> datetime | None:
        return _validate_timezone_aware(value)


class IncidentEvidenceUpdate(BaseModel):
    """Request payload for partially updating an existing evidence item."""

    evidence_type: EvidenceType | None = Field(
        default=None,
        description="Optional updated evidence category.",
    )
    title: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="Optional updated evidence title.",
    )
    description: str | None = Field(
        default=None,
        description="Optional updated evidence description.",
    )
    source: str | None = Field(
        default=None,
        max_length=100,
        description="Optional updated telemetry source.",
    )
    observed_at: datetime | None = Field(
        default=None,
        description="Optional updated timezone-aware observation timestamp.",
    )
    data: dict[str, Any] | None = Field(
        default=None,
        description="Optional updated structured JSON payload.",
    )

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_title(value)

    @field_validator("source")
    @classmethod
    def validate_source(cls, value: str | None) -> str | None:
        return _validate_source(value)

    @field_validator("observed_at")
    @classmethod
    def validate_observed_at(cls, value: datetime | None) -> datetime | None:
        return _validate_timezone_aware(value)


class IncidentEvidenceResponse(BaseModel):
    """Response representation of an incident evidence record."""

    id: int = Field(..., description="Unique identifier of the evidence record.")
    incident_id: int = Field(..., description="ID of the incident this evidence belongs to.")
    evidence_type: str = Field(..., description="Category of the evidence.")
    title: str = Field(..., description="Title of the evidence item.")
    description: str | None = Field(default=None, description="Detailed evidence description.")
    source: str | None = Field(default=None, description="Originating system or tool.")
    observed_at: datetime | None = Field(
        default=None,
        description="Timestamp when the evidence was observed.",
    )
    data: dict[str, Any] | None = Field(
        default=None,
        description="Structured JSON payload associated with the evidence.",
    )
    created_at: datetime = Field(
        ...,
        description="Timestamp when the evidence record was created.",
    )

    model_config = ConfigDict(from_attributes=True)
