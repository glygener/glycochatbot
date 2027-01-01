import json
import re
from difflib import SequenceMatcher
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from browser_auth import (
    blocked,
    ensure_browser_session,
    ensure_signed_in,
    remember_login,
    session_expired,
    show_blocked,
    sign_out,
    forwarded_for,
)
from client import NO_ANSWER, ApiError, GlygenApiClient, error_text
from copy_button import COPY_CSS, copy_button
from pending_answer import PendingAnswer

for parent in [Path(__file__).resolve().parent, *Path(__file__).resolve().parents]:
    env_file = parent / ".env"
    if env_file.exists():
        load_dotenv(env_file)
        break

st.set_page_config(
    page_title="GlyGen Chatbot",
    page_icon="🧬",
    layout="centered",
)

# Phones: keep the "Ask a question" box and its send button compact. The text stays at 16px
# because iOS zooms the whole page when a smaller input gets focus.
MOBILE_CSS = """
<style>
@media (max-width: 640px) {
  [data-testid="stBottomBlockContainer"] {
    padding: 20px 0.75rem 10px; /* scrolling text stops 20px above the question box */
  }
  [data-testid="stChatInput"] > div {
    padding: 0.25rem 0.375rem 0.25rem 0.75rem;
  }
  [data-testid="stChatInput"] textarea {
    font-size: 16px;
    line-height: 1.3;
    min-height: 2.25rem !important;
    max-height: 6.5rem;
    padding-top: 0.45rem;
    padding-bottom: 0.45rem;
  }
  [data-testid="stChatInputSubmitButton"] {
    width: 2rem;
    min-width: 2rem;
    height: 2rem;
    padding: 0;
  }
  [data-testid="stChatInputSubmitButton"] svg {
    width: 1rem;
    height: 1rem;
  }
}
</style>
"""
st.markdown(MOBILE_CSS, unsafe_allow_html=True)

st.markdown(COPY_CSS, unsafe_allow_html=True)

# Names in the chat list start at the left, as in any list, and all at the same place: the open
# chat has a frame, the others get the same room without one. Example questions look like links.
st.markdown(
    '<style>.st-key-chat_list [class*="st-key-chat_"] button '
    "{ padding: 0.25rem 0.5rem; border-width: 1px; border-style: solid; } "
    '.st-key-chat_list [class*="st-key-chat_"] button[kind="tertiary"] '
    "{ border-color: transparent; } "
    '.st-key-chat_list [class*="st-key-chat_"] button > div { justify-content: flex-start; } '
    '.st-key-chat_list [class*="st-key-del_"] button { padding: 0.25rem; min-width: 2.5rem; } '
    '.st-key-chat_list [class*="st-key-del_"] [data-testid="stIconMaterial"] '
    "{ font-size: 1.6rem; width: auto; height: auto; } "
    ".st-key-examples button p { text-decoration: underline; } "
    # room for the copy button of the next question
    "[class*='st-key-failed_'] { padding-bottom: 1.5rem; } "
    ".st-key-status { position: relative; padding-left: 1.75rem; } "
    ".st-key-status > :has([data-testid='stSpinner']) { position: absolute; left: 0; } "
    "@media print { .st-key-writing, .st-key-status { display: none; } }</style>",
    unsafe_allow_html=True,
)

# Printing: a message is a row with its icon and text, and browsers move a row to the next page
# as a whole if it fits there, which leaves the page with the question almost empty. As a plain
# block it starts below the question and goes on on the next page; the icon stays at its left.
# The question box is not printed.
st.markdown(
    """<style>@media print {
      [data-testid="stChatMessage"] { display: block; }
      [data-testid^="stChatMessageAvatar"] { position: absolute; }
      [data-testid="stChatMessageContent"] { margin-left: 2.5rem; }
      [data-testid="stBottom"] { display: none; }
    }</style>""",
    unsafe_allow_html=True,
)

# An unknown path such as /foo already opens this home page; hide Streamlit's "Page not found"
# pop-up that comes with it. The app's own dialog is recognised by its container's key.
st.markdown(
    '<style>[data-testid="stDialog"]:not(:has(.st-key-delete_chat)) '
    "{ display: none !important; }</style>",
    unsafe_allow_html=True,
)

GLYGEN_CONTACT = "https://www.glygen.org/contact-us/"
UNAVAILABLE = "The chatbot is not available right now. Please try again in a few minutes."
CHAT_GONE = "This chat no longer exists."
WELCOME = (
    "Answers come from *Essentials of Glycobiology, Fourth Edition*, with links to the chapters."
)
EXAMPLES = (
    "What is an N-glycan?",
    "How are O-GalNAc glycans synthesized?",
    "What do siglecs bind?",
)

# Streamlit follows new chat messages only while the view is already at the very bottom, and
# then shows the end of an answer. These scripts scroll explicitly instead. "question": the end
# of the chat, with the question just sent (phones: also closes the keyboard). "answer", also
# used when a chat opens: the last question with the start of its answer below it; on phones at
# the top, on larger screens a quarter down, after the end of the previous answer; further up
# if the answer would otherwise start below the middle (long question, "Understood as"). "writing":
# the same place, kept while the text grows until the reader scrolls. "written": the finished
# answer, only moved to that place if the reader has not scrolled.
SCROLL_JS = """
<script>
(() => {
  const target = "%(target)s";  // run %(run)d
  const phone = window.matchMedia("(max-width: 640px), (pointer: coarse)").matches;
  const doc = window.document;
  if (phone && target === "question" && doc.activeElement) doc.activeElement.blur();
  if (target === "written" && window.glycoReading) return;
  window.glycoReading = false;
  const scroll = () => {
    const box = doc.querySelector('[data-testid="stAppScrollToBottomContainer"]');
    const users = doc.querySelectorAll('[data-testid="stChatMessageAvatarUser"]');
    if (!box || !users.length) return;
    const message = users[users.length - 1].closest('[data-testid="stChatMessage"]');
    if (!message) return;
    const top = message.getBoundingClientRect().top - box.getBoundingClientRect().top;
    const header = doc.querySelector('[data-testid="stHeader"]');  // overlays the top
    const covered = header ? header.getBoundingClientRect().height : 0;
    if (target !== "question") {
      // just below the top bar and the question's copy button, or a quarter down
      const down = top - (phone ? covered + 32 : box.clientHeight / 4);
      const all = [...doc.querySelectorAll('[data-testid="stChatMessage"], [class*="st-key-failed_"]')];
      const answer = all[all.indexOf(message) + 1];
      const start = answer && answer.getBoundingClientRect().top - box.getBoundingClientRect().top;
      box.scrollTop += answer ? Math.max(down, start - box.clientHeight / 2) : down;
    } else {
      box.scrollTop = box.scrollHeight;  // question (and "Thinking...") in view
    }
  };
  // Content keeps laying out for a moment after a rerun, and Streamlit may scroll to the end
  // itself; repeat so the position holds, until the user acts or a newer script takes over.
  window.glycoScroll?.abort();
  const run = (window.glycoScroll = new AbortController());
  for (const type of ["wheel", "touchstart", "pointerdown", "keydown"]) {
    doc.addEventListener(type, () => {
      window.glycoReading = target === "writing";
      run.abort();
    }, { signal: run.signal, passive: true });
  }
  // Counted in drawn frames, so a tab opened in the background scrolls when it is shown.
  const times = [0, 150, 400, 900, 1500, 2200, 3000];
  let start = null;
  const frame = (now) => {
    if (run.signal.aborted) return;
    start ??= now;
    if (now - start >= times[0]) {
      if (target === "writing") times[0] += 100;  // until the next script takes over
      else times.shift();
      scroll();
    }
    if (times.length) requestAnimationFrame(frame);
    else run.abort();
  };
  requestAnimationFrame(frame);
})();
</script>
"""


def scroll_chat(target: str) -> None:
    run = st.session_state.get("_scroll_run", 0) + 1
    st.session_state["_scroll_run"] = run  # new text each time, so the script runs again
    st.html(SCROLL_JS % {"target": target, "run": run}, unsafe_allow_javascript=True)


def remember_open_chat(session_id: str | None) -> None:
    """Tell this browser tab which chat is open, for a page refresh (see browser_auth.py)."""
    change = (
        f'sessionStorage.setItem("glyco_open_chat", {json.dumps(session_id)})'
        if session_id
        else 'sessionStorage.removeItem("glyco_open_chat")'
    )
    st.html(f"<script>try {{ {change}; }} catch (e) {{}}</script>", unsafe_allow_javascript=True)


def remember_waiting(session_id: str | None, pending: PendingAnswer | None) -> None:
    """Single chat: tell the tab which question is waiting, until its answer is on the page."""
    if pending:
        start = hidden_messages().get(session_id, 0)
        if not pending.asked:
            start += len(pending.before - {None})
        value = json.dumps(json.dumps({"id": session_id, "from": start}))
        change = f'sessionStorage.setItem("glyco_waiting_chat", {value})'
    else:
        change = 'sessionStorage.removeItem("glyco_waiting_chat")'
    st.html(f"<script>try {{ {change}; }} catch (e) {{}}</script>", unsafe_allow_javascript=True)


LOGIN = "login"
BROWSER_HISTORY = "browser_history"
SINGLE_CHAT = "single_chat"


def get_api_client() -> GlygenApiClient:
    # One client per browser tab: the client holds that tab's access token.
    if "api_client" not in st.session_state:
        st.session_state.api_client = GlygenApiClient(forwarded_for=forwarded_for())
    return st.session_state.api_client


def get_access_mode(client: GlygenApiClient) -> str:
    """The server's CHAT_ACCESS_MODE, asked once per page load."""
    if "access_mode" not in st.session_state:
        server = client.access_mode()
        mode = server["mode"]
        st.session_state.streaming = bool(server.get("streaming"))
        if st.session_state.get("last_access_mode") not in (None, mode):
            # The server was switched to another mode: this chat belongs to the old one.
            for key in ("session_id", "messages"):
                st.session_state.pop(key, None)
        st.session_state.access_mode = st.session_state.last_access_mode = mode
    return st.session_state.access_mode


def render_unavailable(exc: Exception) -> None:
    st.title("GlyGen Chatbot")
    too_many = isinstance(exc, ApiError) and exc.code == "too_many_requests"
    st.error(exc.message if too_many else UNAVAILABLE)


def render_blocked() -> None:
    error = st.session_state.access_error
    st.title("GlyGen Chatbot")
    if error.get("code") == "browser_blocked":
        st.subheader("This browser is blocked")
    else:
        st.subheader("Your username is not enabled")
    st.warning(error.get("message") or "Access to the chatbot is not available.")
    if error.get("code") == "user_disabled" and st.session_state.get("access_mode") == LOGIN:
        if st.button("Sign in with a different username", use_container_width=True):
            sign_out()
            st.rerun()


def render_login(client: GlygenApiClient) -> None:
    st.title("GlyGen Chatbot")
    st.caption("Sign in with your username.")

    with st.form("login_form"):
        username = st.text_input("Username")
        submitted = st.form_submit_button("Sign in", use_container_width=True)
    st.caption(
        "To create an account, please contact the administrator through the "
        f"[GlyGen contact page]({GLYGEN_CONTACT})."
    )
    if submitted:
        username = username.strip()
        if not username:
            st.error("Please enter your username.")
            return
        try:
            remember_login(client, username)
        except Exception as exc:
            if blocked(exc):
                show_blocked(exc)
                st.rerun()
            st.error(error_text(exc))
        else:
            st.rerun()


def show_chat(session_id: str | None, messages: list[dict] | None = None) -> None:
    """Make a chat the open one; None for no chat."""
    st.session_state.pop("session_id", None)
    if session_id:
        st.session_state.session_id = session_id
    st.session_state.messages = messages or []
    st.session_state.pop("chat_error", None)


def load_history(client: GlygenApiClient, session_id: str) -> None:
    data = client.get_messages(session_id)
    messages = data["messages"][hidden_messages().get(session_id, 0):]
    st.session_state.messages = messages
    unanswered = data.get("pending")
    if unanswered and session_id not in pending_answers():
        # Asked before the page was refreshed: wait for it as if it had been asked here.
        pending_answers()[session_id] = PendingAnswer(
            client,
            session_id,
            unanswered["question"],
            before=frozenset(m.get("id") for m in messages),
            asked=True,
        )


def open_session(client: GlygenApiClient, session_id: str) -> None:
    """Switch to an existing chat — never creates a new one."""
    show_chat(session_id)
    try:
        load_history(client, session_id)
    except Exception as exc:
        if isinstance(exc, ApiError) and exc.status == 404:  # deleted in another tab
            show_chat(None)
            st.session_state.chat_error = CHAT_GONE
        else:
            st.session_state.pop("messages", None)  # tried again on the next run
            st.session_state.chat_error = error_text(exc)
    else:
        if st.session_state.messages:
            st.session_state.scroll_to = "answer"


def hidden_messages() -> dict[str, int]:
    """Single chat: number of messages before the question shown after a refresh, by chat."""
    return st.session_state.setdefault("hidden_messages", {})


def restore_waiting(client: GlygenApiClient, stored: object) -> str | None:
    """Single chat after a refresh: a question that was still waiting comes back, with its answer
    but without the messages before it."""
    if not isinstance(stored, dict) or not re.fullmatch(r"[\w-]+", str(stored.get("id"))):
        return None
    session_id, start = stored["id"], stored.get("from")
    try:
        data = client.get_messages(session_id)
    except Exception as exc:
        if not (isinstance(exc, ApiError) and exc.status == 404):
            st.session_state.chat_error = error_text(exc)
        return None
    messages, pending = data["messages"], data.get("pending")
    last = max((n for n, m in enumerate(messages) if m["role"] == "user"), default=-1)
    if pending and (not messages or messages[-1]["role"] != "user"):
        last = len(messages)  # not saved yet
    elif not pending and last < (start if isinstance(start, int) else 0):
        return None  # it never arrived
    hidden_messages()[session_id] = max(last, 0)
    open_session(client, session_id)
    shown = st.session_state.get("messages")
    if shown and shown[-1]["role"] == "user" and session_id not in pending_answers():
        question_failed(shown[-1]["content"], ApiError(0, NO_ANSWER))
    return st.session_state.get("session_id")


def resolve_session_id(client: GlygenApiClient, mode: str) -> str | None:
    """The open chat. After a page load: the chat this tab had open, otherwise the top one in
    the list, which is the chat last written in or a newer empty one. Never creates a chat."""
    if st.session_state.get("session_id"):
        return st.session_state.session_id
    if mode == SINGLE_CHAT:
        # One conversation per page load; it starts with the first question.
        return restore_waiting(client, st.session_state.pop("waiting_chat", None))
    if st.session_state.get("chat_error"):
        return None  # show why no chat is open before opening another

    try:
        sessions = client.list_sessions()
    except Exception:
        return None  # the sidebar reports it

    if not sessions:
        return None

    ids = [session["session_id"] for session in sessions]
    stored = st.session_state.pop("stored_chat", None)
    open_session(client, stored if stored in ids else ids[0])
    return st.session_state.get("session_id")


def render_message(message: dict, key: str) -> None:
    question = message["role"] == "user"
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if question:
            copy_button(message["content"], "Copy question", f"question_{key}")
        else:
            copy_button(message["content"], "Copy answer", f"answer_{key}")
    if question and (corrected := message.get("corrected_question")):
        with st.container(key=f"understood_{key}"):  # a box like the question's, see COPY_CSS
            st.markdown(f"**Understood as:** {mark_corrections(message['content'], corrected)}")
            copy_button(" ".join(corrected.split()), "Copy understood question", f"understood_{key}")


def refill(question: str) -> None:
    """Put a question in the "Ask a question" box, ready to send, on the next run."""
    st.session_state.refill_question = question


def render_welcome() -> None:
    st.subheader("What would you like to know?", anchor=False)
    st.markdown(WELCOME)
    with st.container(horizontal=True, gap="small", vertical_alignment="center", key="examples"):
        st.markdown("Example(s):", width="content")
        for example in EXAMPLES:
            st.button(example, type="tertiary", on_click=refill, args=(example,))


@st.dialog("Delete Chat", on_dismiss="rerun")  # goes on waiting for an answer, see render_chat
def confirm_delete(client: GlygenApiClient, session_id: str) -> None:
    with st.container(key="delete_chat"):  # this key keeps the dialog visible, see above
        st.write("Do you want to delete this chat?")
        with st.container(horizontal=True, horizontal_alignment="right"):
            if st.button("Cancel"):
                st.rerun()
            if st.button("Delete", type="primary"):
                try:
                    client.delete_session(session_id)
                except Exception as exc:
                    if not (isinstance(exc, ApiError) and exc.status == 404):  # already gone
                        st.session_state.chat_error = error_text(exc)
                        st.rerun()
                pending_answers().pop(session_id, None)
                if st.session_state.get("session_id") == session_id:
                    show_chat(None)
                st.rerun()


def mark_corrections(typed: str, corrected: str) -> str:
    """The corrected question as Markdown, on one line, with the words that differ from the typed ones in bold."""

    def parts(word: str) -> tuple[str, ...]:  # "(kitin)?" -> "(", "kitin", ")?"
        return re.fullmatch(r"([\W_]*)(.*?)([\W_]*)", word).groups()

    words = corrected.split()
    before, after = ([parts(word)[1].lower() for word in text] for text in (typed.split(), words))
    kept = set()
    for block in SequenceMatcher(None, before, after, autojunk=False).get_matching_blocks():
        kept.update(range(block.b, block.b + block.size))
    shown = []
    for i, word in enumerate(words):
        start, middle, end = map(chat_label, parts(word))
        shown.append(f"{start}**{middle}**{end}" if middle and i not in kept else start + middle + end)
    return " ".join(shown)


def chat_label(preview: str) -> str:
    """Button labels are Markdown: show the characters of a question as they are."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|~:$<>])", r"\\\1", " ".join(preview.split()))


def render_sidebar(client: GlygenApiClient, mode: str) -> bool:
    """Login mode: user, Sign out, chats. browser_history: chats only. single_chat: none.
    True if it opened the dialog that deletes a chat."""
    if mode == SINGLE_CHAT:
        return False
    user = st.session_state.user
    to_delete = None
    with st.sidebar:
        if mode == LOGIN:
            st.write(f"**{user['first_name']} {user['last_name']}**")
            st.caption(f"@{user['username']}")
            if st.button("Sign out", use_container_width=True):
                sign_out()
                st.rerun()

        if st.button("New chat", use_container_width=True):
            try:
                show_chat(client.create_session()["session_id"])
            except Exception as exc:
                st.session_state.chat_error = error_text(exc)
            st.rerun()

        st.subheader("Your chats", anchor=False)
        try:
            sessions = client.list_sessions()
        except Exception as exc:
            st.error(f"Could not load your chats. {error_text(exc)}")
        else:
            if not sessions:
                st.caption("No chats yet.")
            current_id = st.session_state.get("session_id")
            with st.container(key="chat_list", gap="xxsmall"):
                for session in sessions:
                    session_id = session["session_id"]
                    is_open = session_id == current_id
                    label = chat_label(session["preview"])
                    cols = st.columns([5, 1], gap="xxsmall", vertical_alignment="center")
                    if cols[0].button(
                        f"**{label}**" if is_open else label,
                        key=f"chat_{session_id}",
                        help=label,  # the full name: long ones are cut to fit
                        type="secondary" if is_open else "tertiary",
                        use_container_width=True,
                    ):
                        open_session(client, session_id)
                        st.rerun()
                    if cols[1].button(
                        "",
                        icon=":material/delete:",
                        key=f"del_{session_id}",
                        help="Delete chat",
                        type="tertiary",
                    ):
                        to_delete = session_id
    if to_delete:
        confirm_delete(client, to_delete)
    return to_delete is not None


def pending_answers() -> dict[str, PendingAnswer]:
    """Questions of this browser tab that are still being answered, by chat."""
    return st.session_state.setdefault("pending_answers", {})


def ask_question(client: GlygenApiClient, question: str) -> None:
    """Send a question in the background; the next run waits for its answer."""
    messages = st.session_state.setdefault("messages", [])
    messages.append({"role": "user", "content": question})
    render_message(messages[-1], key=str(len(messages) - 1))
    st.session_state.scroll_to = "question"
    try:
        if not st.session_state.get("session_id"):
            st.session_state.session_id = client.create_session()["session_id"]
    except Exception as exc:
        question_failed(question, exc)
    else:
        session_id = st.session_state.session_id
        pending_answers()[session_id] = PendingAnswer(
            client,
            session_id,
            question,
            streaming=st.session_state.get("streaming", False),
            before=frozenset(m.get("id") for m in st.session_state.get("messages") or []),
        )
    st.rerun()


def question_failed(question: str, exc: Exception) -> None:
    if blocked(exc):
        show_blocked(exc)
        st.rerun()
    st.session_state.chat_error = error_text(exc)
    refill(question)  # ready to send again
    st.session_state.scroll_to = "question"


def show_pending(client: GlygenApiClient, session_id: str | None) -> PendingAnswer | None:
    """The open chat's question if it is still being answered; shows the result if it is done."""
    pending = pending_answers().get(session_id)
    if pending is None:
        return None
    finished = pending.done.is_set()  # before loading, so a finished answer is in the history
    messages = st.session_state.setdefault("messages", [])
    asked = {"role": "user", "content": pending.question}
    if finished:
        del pending_answers()[session_id]
        try:
            load_history(client, session_id)
        except Exception:  # the answer is here all the same
            if pending.error is None:
                messages.append({"role": "assistant", "content": pending.answer})
        if pending.error is None:
            st.session_state.scroll_to = "written" if pending.text else "answer"
            return None
        question_failed(pending.question, pending.error)
        messages = st.session_state.messages
        last = messages[-1] if messages else {}
        if last.get("failed") and last.get("id") not in pending.before:
            st.session_state.pop("chat_error", None)  # the backend saved it in the chat
            return None
    # The backend may not have saved the question yet, or not at all.
    if not messages or messages[-1]["role"] != "user":
        messages.append(asked)
    if pending.corrected_question:
        messages[-1]["corrected_question"] = pending.corrected_question
    st.session_state.scroll_to = "question"
    return None if finished else pending


def wait_for_answer(pending: PendingAnswer, dialog: bool = False) -> None:
    # Not printed, like the status below it, see above. The empty place takes away the text of
    # another chat, which would otherwise stay on the page until this one has its own.
    writing = st.container(key="writing").empty()
    place, text, status = None, "", ""
    with st.container(key="status"):
        # Its text is next to it: a spinner whose own text changes disappears for a moment.
        label = st.empty()
        if dialog:
            # A dialog's buttons only work once the page's run has ended. Closing it starts a
            # new run, which goes on waiting.
            label.markdown(pending.status)
            if pending.text:
                writing.chat_message("assistant").markdown(pending.text)
            return
        with st.spinner(""):
            while not pending.done.wait(0.2 if status else 0):
                # Using the session state lets Streamlit stop this run when something is clicked.
                asked = st.session_state.messages[-1]
                if pending.corrected_question and not asked.get("corrected_question"):
                    st.rerun()  # shows it below the question, see show_pending
                if pending.status != status:
                    status = pending.status
                    label.markdown(status)
                if pending.text == text:
                    continue
                text = pending.text
                if place is None:
                    place = writing.chat_message("assistant").empty()
                    scroll_chat("writing")
                place.markdown(text)
    st.rerun()


def render_chat(client: GlygenApiClient, mode: str) -> None:
    user = st.session_state.user

    if mode == LOGIN:
        st.title(f"Hello, {user['first_name']}!")
        # The internal backend URL (issue #43) is not shown to users.
        st.caption(f"Signed in as @{user['username']}")
    else:
        st.title("GlyGen Chatbot")
        st.caption("Ask a question about glycobiology.")

    session_id = resolve_session_id(client, mode)  # first, so the sidebar can mark it
    pending = show_pending(client, session_id)
    dialog = render_sidebar(client, mode)

    if session_id and "messages" not in st.session_state:
        open_session(client, session_id)
        pending = pending or show_pending(client, session_id)

    # The box stays at the bottom of the page; asked for first, so that the welcome text is
    # gone while the first question is answered.
    if "refill_question" in st.session_state:
        st.session_state.question = st.session_state.pop("refill_question")
    question = st.chat_input("Ask a question...", key="question", disabled=pending is not None)
    if question:
        st.session_state.pop("chat_error", None)

    messages = st.session_state.get("messages") or []
    error = st.session_state.get("chat_error")
    welcome = st.empty()  # a place of its own, so the text goes as soon as a question is sent
    if not messages and not question:
        with welcome.container():
            render_welcome()
    for number, message in enumerate(messages):
        if message.get("failed"):
            with st.container(key=f"failed_{number}"):
                st.error(message["content"])
        else:
            render_message(message, key=str(number))
    if error:
        st.error(error)
    if question:
        ask_question(client, question)

    if mode == SINGLE_CHAT:
        remember_waiting(session_id, pending)
    else:
        remember_open_chat(st.session_state.get("session_id"))
    if target := st.session_state.pop("scroll_to", None):
        scroll_chat(target)
    if pending:
        wait_for_answer(pending, dialog)  # last: everything else on the page is ready to use


def main() -> None:
    client = get_api_client()
    try:
        mode = get_access_mode(client)
        if mode == LOGIN:
            signed_in = ensure_signed_in(client)
        else:
            signed_in = ensure_browser_session(client)
    except Exception as exc:
        render_unavailable(exc)
        return

    if st.session_state.get("access_error"):
        render_blocked()
        return
    if not signed_in:
        render_login(client)
        return

    client.set_token(st.session_state.access_token)
    try:
        st.session_state.user = client.me()
    except Exception as exc:
        if blocked(exc):
            # Turned off since the last request: show why instead of the chat.
            show_blocked(exc)
            st.rerun()
        if st.session_state.get("reauth_failed"):
            # A fresh token was rejected too: stop instead of retrying in a loop.
            render_unavailable()
            return
        st.session_state.reauth_failed = True
        st.session_state.pop("access_mode", None)  # ask again: the mode may have changed
        if mode == LOGIN:
            # Token rejected (expired or revoked): sign in again with the stored username.
            session_expired(client)
        else:
            for key in ("access_token", "user"):
                st.session_state.pop(key, None)
        st.rerun()
    st.session_state.pop("reauth_failed", None)
    render_chat(client, mode)


if __name__ == "__main__":
    main()
