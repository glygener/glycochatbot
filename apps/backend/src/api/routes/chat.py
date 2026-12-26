from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from api.answer_stream import stream_answer
from api.auth import get_current_owner
from api.rate_limit import limit_questions, may_save_refused
from api.schemas import ChatRequest, ChatResponse
from api.service import get_orchestrator
from session.owner import ChatOwner

router = APIRouter(prefix="/api/v1", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    owner: ChatOwner = Depends(get_current_owner),
) -> ChatResponse:
    _check_limit(request, owner)
    return get_orchestrator().chat(request.session_id, _question(request), owner)


@router.post("/chat/stream")
async def chat_stream(
    request: ChatRequest,
    owner: ChatOwner = Depends(get_current_owner),
) -> StreamingResponse:
    """The same as /chat, sent while the answer is written (see api/answer_stream.py)."""
    await run_in_threadpool(_check_limit, request, owner)
    question = _question(request)
    orchestrator = await run_in_threadpool(get_orchestrator)
    await run_in_threadpool(orchestrator.check_session, request.session_id, owner)

    def answer(on_progress) -> dict:
        return orchestrator.chat(request.session_id, question, owner, on_progress).model_dump(mode="json")

    return StreamingResponse(
        stream_answer(answer),
        media_type="application/x-ndjson",
        # nginx passes each line on at once instead of collecting them.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _check_limit(request: ChatRequest, owner: ChatOwner) -> None:
    """Refuses a question over the limit, and keeps it in the chat with the message about it."""
    try:
        limit_questions(owner)
    except HTTPException as refusal:
        question = request.question.strip()
        if question and may_save_refused(owner):
            get_orchestrator().save_refused(
                request.session_id, question, owner, refusal.detail["message"]
            )
        raise


def _question(request: ChatRequest) -> str:
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    return question
