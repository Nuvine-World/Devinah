from fastapi import APIRouter, Request, Response

from devinah.core.readiness import check_readiness
from devinah.schemas.health import HealthResponse, ReadinessResponse

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Liveness does not require a database or model service."""
    return HealthResponse()


@router.get(
    "/ready", response_model=ReadinessResponse, responses={503: {"model": ReadinessResponse}}
)
async def readiness(request: Request, response: Response) -> ReadinessResponse:
    report = await check_readiness(request.app.state.settings, request.app.state.http_client)
    response.status_code = 200 if report.status == "ready" else 503
    response.headers["Cache-Control"] = "no-store"
    return report
