"""A question being answered in the background, so the visitor can open other chats meanwhile.

Streamlit stops a page's script when something is clicked. The request therefore runs in a
thread of its own; the page only waits for it, and finds it again when the chat is reopened.
"""

import copy
import threading


class PendingAnswer:
    def __init__(self, client, session_id: str, question: str) -> None:
        self.question = question
        self.answer: str | None = None
        self.error: Exception | None = None
        self.done = threading.Event()
        # A copy keeps this sign-in's token, also if the visitor logs out before the answer.
        args = (copy.copy(client), session_id)
        threading.Thread(target=self._ask, args=args, daemon=True).start()

    def _ask(self, client, session_id: str) -> None:
        try:
            self.answer = client.chat(session_id, self.question)["answer"]
        except Exception as exc:
            self.error = exc
        finally:
            self.done.set()
