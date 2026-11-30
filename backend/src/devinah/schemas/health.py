from typing import Literal

from pydantic import BaseModel


class DependencyStatus(BaseModel):
    status: Literal["ready", "unavailable", "missing_extension", "missing_model"]
    detail: str


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "devinah-api"


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    dependencies: dict[str, DependencyStatus]
