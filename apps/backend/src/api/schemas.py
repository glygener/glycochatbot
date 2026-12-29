from pydantic import BaseModel, Field

from rag.schemas import RAGResponse, SourceCitation


class RegisterRequest(BaseModel):
    first_name: str = Field(min_length=1, max_length=120)
    last_name: str = Field(min_length=1, max_length=120)
    username: str = Field(min_length=3, max_length=32)
    email: str | None = None
    browser_id: str | None = None
    user_agent: str | None = None  # stored as browser_uuids.browser_info


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    browser_id: str | None = None
    user_agent: str | None = None  # stored as browser_uuids.browser_info


class BrowserLoginRequest(BaseModel):
    browser_id: str = Field(min_length=1, max_length=64)
    user_agent: str | None = None


class AccessModeResponse(BaseModel):
    mode: str  # login | browser_history | single_chat
    show_history: bool
    widget: bool = False  # React: the home page is the widget's sample page
    streaming: bool = False  # CHAT_STREAMING: ask with /chat/stream instead of /chat


class UserResponse(BaseModel):
    """The signed-in user; the names and id are empty in the modes without sign-in."""

    user_id: str | None = None
    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    is_enabled: bool = True


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class ChatRequest(BaseModel):
    session_id: str
    question: str = Field(min_length=1)


class ChatResponse(BaseModel):
    session_id: str
    question: str
    question_type: str
    answer: str
    confidence: str
    in_scope: bool
    sources: list[SourceCitation] = Field(default_factory=list)
    refusal_reason: str | None = None
    # Seconds per step, for the messages table only: never part of a reply to the user.
    step_seconds: dict[str, float] | None = Field(default=None, exclude=True)
    names_topic: bool | None = Field(default=None, exclude=True)
    searched_question: str | None = Field(default=None, exclude=True)
    corrected_question: str | None = Field(default=None, exclude=True)
    preferences: list[str] | None = Field(default=None, exclude=True)


class SessionCreateResponse(BaseModel):
    session_id: str
    created_at: str


class SessionSummaryResponse(BaseModel):
    session_id: str
    created_at: str
    preview: str


class MessageItem(BaseModel):
    id: str
    role: str
    content: str
    sources: list[SourceCitation] = Field(default_factory=list)
    created_at: str
    # On a question: ``content`` with its spelling and hyphens corrected, if that was needed.
    corrected_question: str | None = None
    failed: bool = False  # says that there is no answer; shown as an error


class PendingAnswer(BaseModel):
    """A question that is still being answered (see api/in_progress.py)."""

    question: str
    stage: str | None = None  # as in /chat/stream; None without streaming
    text: str = ""  # the answer so far
    corrected_question: str | None = None  # see MessageItem


class SessionMessagesResponse(BaseModel):
    session_id: str
    messages: list[MessageItem]
    pending: PendingAnswer | None = None


class HealthResponse(BaseModel):
    status: str
    # None until the first background dependency check has finished.
    chroma_ready: bool | None = None
    database_ready: bool | None = None
    # Live pool usage: database connections and LLM call slots (in_use / waiting / size).
    database_pool: dict | None = None
    llm_slots: dict | None = None


class StatusResponse(BaseModel):
    embedding_model: str
    reranker_model: str
    llm_option: str
    llm_provider: str
    llm_model: str
    collection_name: str
    chroma_dir: str
    chroma_host: str | None = None


def rag_to_chat(
    session_id: str,
    question: str,
    question_type: str,
    rag: RAGResponse,
) -> ChatResponse:
    return ChatResponse(
        session_id=session_id,
        question=question,
        question_type=question_type,
        answer=rag.answer,
        confidence=rag.confidence,
        in_scope=rag.in_scope,
        sources=rag.sources,
        refusal_reason=rag.refusal_reason,
        step_seconds=rag.step_seconds,
        names_topic=rag.names_topic,
        searched_question=rag.searched_question,
        corrected_question=rag.corrected_question,
        preferences=rag.preferences,
    )
