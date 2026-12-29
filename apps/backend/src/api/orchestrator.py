import json
import logging
import os
from collections.abc import Callable

from fastapi import HTTPException

from api import in_progress
from api.answer_stream import failure_text
from api.formatting import best_source, format_display_answer
from api.schemas import ChatResponse, MessageItem, PendingAnswer, SessionMessagesResponse, rag_to_chat
from llm.usage import track_usage
from rag.config import RAGConfig
from rag.pipeline import RAGPipeline
from rag.schemas import RAGResponse
from session.about import about_answer
from session.helpers import (
    build_name_question_answer,
    build_conversation_history,
    build_planner_conversation,
    build_name_statement_answer,
    enrich_query_with_history,
    extract_display_name,
    format_history,
    past_answers,
    without_preference_messages,
)
from session.memory import build_recap_answer, is_name_statement
from session.router import QuestionType, classify_question
from session.owner import ChatOwner
from session.store import SessionStore

logger = logging.getLogger("api.chat")


class ChatOrchestrator:
    def __init__(self, store: SessionStore, rag: RAGPipeline | None = None) -> None:
        self.store = store
        self._rag = rag
        self.config = rag.config if rag is not None else RAGConfig.from_env()

    @property
    def rag(self) -> RAGPipeline:
        if self._rag is None:
            from api.dependencies import get_rag_pipeline

            self._rag = get_rag_pipeline()
            self.config = self._rag.config
        return self._rag

    def check_session(self, session_id: str, owner: ChatOwner) -> None:
        if self.store.get_session(session_id, owner) is None:
            raise HTTPException(status_code=404, detail="Session not found.")

    def chat(
        self,
        session_id: str,
        question: str,
        owner: ChatOwner,
        on_progress: Callable[[str, str], None] | None = None,
    ) -> ChatResponse:
        """Answers and saves a question. ``on_progress`` gets the stages and the text of a textbook
        answer while it is made (see ``RAGPipeline.ask``); the sources below it come with the
        finished answer only.

        If there is no answer, the message about it is saved in its place."""
        self.check_session(session_id, owner)
        question = question.strip()
        with in_progress.answering(session_id, question) as answer:
            return self._answer(session_id, question, answer.follow(on_progress))

    def _answer(
        self,
        session_id: str,
        question: str,
        on_progress: Callable[[str, str], None] | None,
    ) -> ChatResponse:
        question_type = classify_question(question)
        # Saved failure messages are for the reader; the model gets no part of them.
        prior_messages = [
            m for m in self.store.get_messages(session_id) if not getattr(m, "failed", False)
        ]

        asked = self.store.add_message(
            session_id,
            role="user",
            content=question,
        )

        with track_usage() as usage:
            try:
                if question_type == QuestionType.SESSION_NAME:
                    response = self._handle_name(session_id, question, prior_messages)
                elif question_type == QuestionType.SESSION_RECAP:
                    response = self._handle_recap(session_id, question)
                elif question_type == QuestionType.ABOUT_TUTOR:
                    response = self._handle_about(session_id, question)
                elif question_type == QuestionType.OUT_OF_SCOPE:
                    response = self._handle_out_of_scope(session_id, question)
                else:
                    response = self._handle_textbook(session_id, question, prior_messages, on_progress)
            except Exception as exc:
                self._save_failure(session_id, asked.id, exc, usage)
                raise

        response = self._prepare_display_response(response)
        citations = [source.model_dump() for source in response.sources]
        self.store.add_message(
            session_id,
            role="assistant",
            content=response.answer,
            citations=citations,
            output_tokens=usage.output_tokens,
            total_tokens=usage.total_tokens,
            step_seconds=response.step_seconds,
        )
        self.store.set_input_tokens(asked.id, usage.input_tokens)
        if response.names_topic is not None:
            self.store.set_names_topic(asked.id, response.names_topic)
        searched = response.searched_question or ""
        if searched and searched.split() != question.split():
            # Next to the question, which stays as the user typed it.
            self.store.set_searched_question(asked.id, searched)
        if response.corrected_question:
            self.store.set_corrected_question(asked.id, response.corrected_question)
        if response.preferences is not None:
            self.store.set_preferences(session_id, response.preferences)
        return response

    def save_refused(self, session_id: str, question: str, owner: ChatOwner, message: str) -> None:
        """Keeps a question that was over the request limit, like one that failed."""
        try:
            if self.store.get_session(session_id, owner) is None:
                return
            asked = self.store.add_message(session_id, role="user", content=question)
            self.store.add_message(
                session_id, role="assistant", content=message, output_tokens=0, total_tokens=0, failed=True
            )
            self.store.set_input_tokens(asked.id, 0)
        except Exception:  # the visitor gets the message about the limit all the same
            logger.exception("Could not save a question over the limit")

    def _save_failure(self, session_id: str, asked_id: str, exc: Exception, usage) -> None:
        """The tokens are those of the model calls that did work, 0 if there were none."""
        try:
            self.store.add_message(
                session_id,
                role="assistant",
                content=failure_text(exc),
                output_tokens=usage.output_tokens,
                total_tokens=usage.total_tokens,
                failed=True,
            )
            self.store.set_input_tokens(asked_id, usage.input_tokens)
        except Exception:  # e.g. the database is down; the first error is the one to report
            logger.exception("Could not save that a question failed")

    @staticmethod
    def _prepare_display_response(response: ChatResponse) -> ChatResponse:
        trimmed_sources = best_source(response.sources)
        # Only textbook answers get a source footer; refusals and session replies do not.
        is_textbook_answer = (
            response.question_type == QuestionType.TEXTBOOK_RAG.value and response.in_scope
        )
        if not response.in_scope:
            trimmed_sources = []
        display_answer = format_display_answer(
            response.answer,
            trimmed_sources,
            show_book_fallback=is_textbook_answer,
        )
        return response.model_copy(update={
            "answer": display_answer,
            "sources": trimmed_sources,
        })

    def _handle_name(
        self,
        session_id: str,
        question: str,
        prior_messages: list,
    ) -> ChatResponse:
        if is_name_statement(question):
            name = extract_display_name(question)
            if not name:
                rag = self._refusal("I could not parse the name from your message.")
                return rag_to_chat(session_id, question, QuestionType.SESSION_NAME.value, rag)

            return ChatResponse(
                session_id=session_id,
                question=question,
                question_type=QuestionType.SESSION_NAME.value,
                answer=build_name_statement_answer(name),
                confidence="high",
                in_scope=True,
                sources=[],
            )

        answer, found = build_name_question_answer(prior_messages)
        return ChatResponse(
            session_id=session_id,
            question=question,
            question_type=QuestionType.SESSION_NAME.value,
            answer=answer,
            confidence="high" if found else "medium",
            in_scope=True,
            sources=[],
        )

    def _handle_recap(self, session_id: str, question: str) -> ChatResponse:
        questions = self.store.get_user_questions(session_id)
        if questions and questions[-1].strip().lower() == question.strip().lower():
            questions = questions[:-1]
        answer = build_recap_answer(questions)
        return ChatResponse(
            session_id=session_id,
            question=question,
            question_type=QuestionType.SESSION_RECAP.value,
            answer=answer,
            confidence="high",
            in_scope=True,
            sources=[],
        )

    def _handle_about(self, session_id: str, question: str) -> ChatResponse:
        return ChatResponse(
            session_id=session_id,
            question=question,
            question_type=QuestionType.ABOUT_TUTOR.value,
            answer=about_answer(question),
            confidence="high",
            in_scope=True,
            sources=[],
        )

    def _handle_out_of_scope(self, session_id: str, question: str) -> ChatResponse:
        rag = RAGResponse(
            answer=(
                "I can only help with glycobiology questions and this chat session. "
                "Please ask a glycobiology question."
            ),
            confidence="insufficient",
            in_scope=False,
            sources=[],
            refusal_reason="Question is outside glycobiology.",
        )
        return rag_to_chat(session_id, question, QuestionType.OUT_OF_SCOPE.value, rag)

    def _handle_textbook(
        self,
        session_id: str,
        question: str,
        prior_messages: list,
        on_progress: Callable[[str, str], None] | None = None,
    ) -> ChatResponse:
        streaming = {"on_progress": on_progress} if on_progress else {}
        if preferences := self.store.get_preferences(session_id):
            streaming["preferences"] = preferences
        prior_messages = without_preference_messages(prior_messages)
        enriched = enrich_query_with_history(question, prior_messages)
        history = build_conversation_history(prior_messages, self.config.history_turns)
        if history:
            # The planner decides whether this is a follow-up; it need not contain "it" or
            # "that" ("Why not?", "Which sugar is added first?").
            rag_response = self.rag.ask(
                enriched,
                routing_text=question,
                history=format_history(history),
                question=question,
                condense=True,
                conversation=build_planner_conversation(
                    prior_messages, self.config.history_turns, self.config.planner_earlier_answers
                ),
                past_answers=past_answers(prior_messages, self.config.history_turns),
                **streaming,
            )
        else:
            rag_response = self.rag.ask(enriched, routing_text=question, **streaming)
        return rag_to_chat(
            session_id,
            question,
            (QuestionType.ABOUT_TUTOR if rag_response.about
             else QuestionType.SESSION_PREFERENCES if rag_response.only_preferences
             else QuestionType.TEXTBOOK_RAG).value,
            rag_response,
        )

    @staticmethod
    def _refusal(reason: str) -> RAGResponse:
        return RAGResponse(
            answer=reason,
            confidence="insufficient",
            in_scope=False,
            sources=[],
            refusal_reason=reason,
        )

    def get_session_messages(self, session_id: str, owner: ChatOwner) -> SessionMessagesResponse:
        session = self.store.get_session(session_id, owner)
        if session is None:
            raise HTTPException(status_code=404, detail="Session not found.")

        pending = in_progress.current(session_id)
        messages = self.store.get_messages(session_id)
        if pending is not None and in_progress.current(session_id) is not pending:
            # Finished meanwhile: the answer may be newer than these messages.
            pending = in_progress.current(session_id)
            messages = self.store.get_messages(session_id)
        pending = pending or in_progress.perhaps_elsewhere(messages)

        items: list[MessageItem] = []
        for message in messages:
            sources = []
            if message.citations_json:
                sources = json.loads(message.citations_json)
            items.append(
                MessageItem(
                    id=message.id,
                    role=message.role,
                    content=message.content,
                    sources=sources,
                    created_at=message.created_at,
                    failed=message.failed,
                    corrected_question=message.corrected_question,
                )
            )

        return SessionMessagesResponse(
            session_id=session_id,
            messages=items,
            pending=pending and PendingAnswer(
                question=pending.question, stage=pending.stage, text=pending.text,
                corrected_question=pending.corrected_question,
            ),
        )

    def get_status(self) -> dict:
        config: RAGConfig = self.config
        return {
            "embedding_model": config.embedding_model,
            "reranker_model": config.reranker_model,
            "llm_option": config.llm_option,
            "llm_provider": config.llm_provider,
            "llm_model": config.llm_model,
            "collection_name": config.collection_name,
            "chroma_dir": str(config.chroma_dir),
            "chroma_host": os.getenv("CHROMA_HOST"),
        }
