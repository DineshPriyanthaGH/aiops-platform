from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class IncidentSeverity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class IncidentStatus(str, Enum):
    OPEN = "open"
    INVESTIGATING = "investigating"
    RESOLVED = "resolved"
    CLOSED = "closed"


class IncidentCreate(BaseModel):
    infrastructure_id: int = Field(gt=0)
    title: str = Field(min_length=3, max_length=200)
    description: str | None = None
    severity: IncidentSeverity


class IncidentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = None
    severity: IncidentSeverity | None = None


class IncidentStatusUpdate(BaseModel):
    status: IncidentStatus


class IncidentResponse(BaseModel):
    id: int
    infrastructure_id: int
    title: str
    description: str | None
    severity: str
    status: str | None
    detected_at: datetime | None

    model_config = ConfigDict(from_attributes=True)