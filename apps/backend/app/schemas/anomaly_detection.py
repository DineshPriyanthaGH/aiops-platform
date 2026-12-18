from datetime import datetime

from pydantic import BaseModel, Field


class AnomalyDetectionRequest(BaseModel):
    infrastructure_id: int = Field(gt=0)


class AnomalyDetectionResponse(BaseModel):
    infrastructure_id: int
    cpu_usage_percent: float
    prediction: str
    anomaly_probability: float
    normal_probability: float
    incident_created: bool
    incident_id: int | None = None
    message: str
    detected_at: datetime