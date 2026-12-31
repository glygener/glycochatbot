from fastapi import APIRouter, Depends, HTTPException

from api import access
from api.auth import get_current_owner
from api.dependencies import get_session_store
from api.schemas import (
    SessionCreateResponse,
    SessionMessagesResponse,
    SessionSummaryResponse,
)
from api.service import get_orchestrator
from session.owner import ChatOwner

# Each address has one purpose. Those that only read take GET and POST, with the same reply.
router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("/create", response_model=SessionCreateResponse)
def create_session(owner: ChatOwner = Depends(get_current_owner)) -> SessionCreateResponse:
    session = get_session_store().create_session(owner)
    return SessionCreateResponse(session_id=session.id, created_at=session.created_at)


@router.get("/list", response_model=list[SessionSummaryResponse])
@router.post("/list", response_model=list[SessionSummaryResponse])
def list_sessions(owner: ChatOwner = Depends(get_current_owner)) -> list[SessionSummaryResponse]:
    if not access.shows_history():
        return []  # single_chat: past chats are kept but never shown
    store = get_session_store()
    return [
        SessionSummaryResponse(
            session_id=session.id,
            created_at=session.created_at,
            preview=session.preview,
        )
        for session in store.list_sessions(owner)
    ]


@router.delete("/{session_id}/delete")
@router.post("/{session_id}/delete")  # some networks block DELETE
def delete_session(
    session_id: str,
    owner: ChatOwner = Depends(get_current_owner),
) -> dict[str, bool]:
    deleted = get_session_store().delete_session(session_id, owner)
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found.")
    return {"deleted": True}


@router.get("/{session_id}/messages", response_model=SessionMessagesResponse)
@router.post("/{session_id}/messages", response_model=SessionMessagesResponse)
def get_messages(
    session_id: str,
    owner: ChatOwner = Depends(get_current_owner),
) -> SessionMessagesResponse:
    return get_orchestrator().get_session_messages(session_id, owner)
