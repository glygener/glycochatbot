"""A question being answered in the background, so the visitor can open other chats meanwhile.

Streamlit stops a page's script when something is clicked. The request therefore runs in a
thread of its own; the page only waits for it, and finds it again when the chat is reopened.
With CHAT_STREAMING on, ``status`` says what is being done and ``text`` is the answer so far.
"""

import copy
import threading


STATUS = {"searching": "Searching the book...", "preparing": "Preparing the answer..."}


class PendingAnswer:
    def __init__(self, client, session_id: str, question: str, streaming: bool = False,
                 before: frozenset = frozenset(), asked: bool = False) -> None:
        self.question = question
        self.asked = asked  # already asked, by the page before a refresh or in another tab
        self.streaming = streaming
        self.before = before  # ids of the messages the chat had when it was asked
        self.status = "Thinking..."
        self.text = ""
        self.corrected_question: str | None = None  # if its spelling or hyphens were corrected
        self.answer: str | None = None
        self.error: Exception | None = None
        self.done = threading.Event()
        # A copy keeps this sign-in's token, also if the visitor signs out before the answer.
        args = (copy.copy(client), session_id)
        threading.Thread(target=self._ask, args=args, daemon=True).start()

    def _ask(self, client, session_id: str) -> None:
        try:
            if self.asked:
                result = client.follow_answer(session_id, self._on_event)
            elif self.streaming:
                result = client.chat_stream(session_id, self.question, self._on_event)
            else:
                result = client.chat(session_id, self.question)
            self.answer = result["answer"]
        except Exception as exc:
            self.error = exc
        finally:
            self.done.set()

    def _on_event(self, event: dict) -> None:
        if event["type"] == "text":
            self.text = event["text"]
            self.status = "Writing the answer..."
        elif event["type"] == "stage":
            self.status = STATUS.get(event["stage"], self.status)
        elif event["type"] == "corrected_question":
            self.corrected_question = event["corrected_question"]
