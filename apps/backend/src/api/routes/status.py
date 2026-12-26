from fastapi import APIRouter, Depends

from api.auth import require_interface
from api.schemas import StatusResponse
from api.service import get_orchestrator

router = APIRouter(prefix="/api/v1", tags=["status"])


@router.get("/status", response_model=StatusResponse, dependencies=[Depends(require_interface)])
def status() -> StatusResponse:
    data = get_orchestrator().get_status()
    return StatusResponse(**data)
