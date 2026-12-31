"""Which models and search index are in use. Like the health checks only for the server itself: not
under /chatbot_api, so React's web server does not pass it on."""

from fastapi import APIRouter

from api.schemas import StatusResponse
from api.service import get_orchestrator

router = APIRouter(tags=["status"])


@router.get("/status", response_model=StatusResponse)
def status() -> StatusResponse:
    return StatusResponse(**get_orchestrator().get_status())
