from pydantic import BaseModel, Field


class SourceCitation(BaseModel):
    source_id: int
    page: int | None = None
    page_label: str | None = None
    book_name: str | None = None
    # "Book 1" or "Paper 1" as used in the answer text; None when it cites a single book.
    label: str | None = None
    chapter_number: int | str | None = None
    chapter_name: str | None = None
    chapter_url: str | None = None
    excerpt: str = ""
    relevance: str = ""
    # True when the model cited this source; False for other chapters among the retrieved
    # passages ("Related chapters"). Defaults to True so stored citations keep loading.
    cited: bool = True


class RAGResponse(BaseModel):
    answer: str
    confidence: str = Field(default="medium", description="high | medium | low | insufficient")
    in_scope: bool = True
    sources: list[SourceCitation] = Field(default_factory=list)
    refusal_reason: str | None = None
    # Seconds per step, for the messages table only: never part of a reply to the user.
    step_seconds: dict[str, float] | None = Field(default=None, exclude=True)
    # Whether the question names a topic itself ("Why not?" does not); None if not looked at.
    names_topic: bool | None = Field(default=None, exclude=True)
    # The question as it was searched: spelling corrected, hyphens restored, a follow-up made
    # complete. Saved only if it differs from what the user typed.
    searched_question: str | None = Field(default=None, exclude=True)
    # As typed, with only spelling and hyphens corrected; None if there was nothing to correct.
    corrected_question: str | None = Field(default=None, exclude=True)
    # All preferences of the user that hold from now on; None if the message changed nothing.
    preferences: list[str] | None = Field(default=None, exclude=True)
    only_preferences: bool = Field(default=False, exclude=True)  # nothing else was asked
    about: bool = Field(default=False, exclude=True)  # asks about the chatbot itself, in another language
