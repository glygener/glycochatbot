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
)
from client import GlygenApiClient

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
    padding: 0.5rem 0.75rem 0.75rem 0.75rem;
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

# An unknown path such as /foo already opens this home page; hide Streamlit's "Page not found"
# pop-up that comes with it. The app has no dialogs of its own (don't add st.dialog without
# removing this).
st.markdown('<style>[data-testid="stDialog"] { display: none !important; }</style>',
            unsafe_allow_html=True)

# Phones: Streamlit follows new chat messages only while the view is already at the very
# bottom. Opening and closing the on-screen keyboard resizes the page, so after sending a
# question the view often stays where it was. On phone-sized or touch screens these scripts
# scroll explicitly instead: "question" closes the keyboard and shows the question just sent;
# "answer" puts that question at the top with the start of the answer below it. Desktop keeps
# Streamlit's own behaviour.
SCROLL_JS = """
<script>
(() => {
  const target = "%(target)s";  // run %(run)d
  if (!window.matchMedia("(max-width: 640px), (pointer: coarse)").matches) return;
  const doc = window.document;
  if (target === "question" && doc.activeElement) doc.activeElement.blur();
  const scroll = () => {
    const box = doc.querySelector('[data-testid="stAppScrollToBottomContainer"]');
    const users = doc.querySelectorAll('[data-testid="stChatMessageAvatarUser"]');
    if (!box || !users.length) return;
    const message = users[users.length - 1].closest('[data-testid="stChatMessage"]');
    if (!message) return;
    const top = message.getBoundingClientRect().top - box.getBoundingClientRect().top;
    const header = doc.querySelector('[data-testid="stHeader"]');  // overlays the top
    const covered = header ? header.getBoundingClientRect().height : 0;
    if (target === "answer") {
      box.scrollTop += top - covered - 8;  // question just below the top bar, answer below
    } else {
      box.scrollTop = box.scrollHeight;  // question (and "Thinking...") in view
    }
  };
  // Content keeps laying out for a moment after a rerun; repeat so the position holds.
  [0, 150, 400, 900].forEach((ms) => setTimeout(scroll, ms));
})();
</script>
"""


def scroll_chat(target: str) -> None:
    run = st.session_state.get("_scroll_run", 0) + 1
    st.session_state["_scroll_run"] = run  # new text each time, so the script runs again
    st.html(SCROLL_JS % {"target": target, "run": run}, unsafe_allow_javascript=True)


LOGIN = "login"
BROWSER_HISTORY = "browser_history"
SINGLE_CHAT = "single_chat"


def get_api_client() -> GlygenApiClient:
    # One client per browser tab: the client holds that tab's access token.
    if "api_client" not in st.session_state:
        st.session_state.api_client = GlygenApiClient()
    return st.session_state.api_client


def get_access_mode(client: GlygenApiClient) -> str:
    """The server's CHAT_ACCESS_MODE, asked once per page load."""
    if "access_mode" not in st.session_state:
        mode = client.access_mode()["mode"]
        if st.session_state.get("last_access_mode") not in (None, mode):
            # The server was switched to another mode: this chat belongs to the old one.
            for key in ("session_id", "messages"):
                st.session_state.pop(key, None)
        st.session_state.access_mode = st.session_state.last_access_mode = mode
    return st.session_state.access_mode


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
            st.error(str(exc))
        else:
            st.rerun()


def load_history(client: GlygenApiClient, session_id: str) -> None:
    data = client.get_messages(session_id)
    st.session_state.messages = data["messages"]


def open_session(client: GlygenApiClient, session_id: str) -> None:
    """Switch to an existing chat — never creates a new one."""
    st.session_state.session_id = session_id
    load_history(client, session_id)


def resolve_session_id(client: GlygenApiClient, mode: str) -> str | None:
    """Reuse current or latest existing session. Do not create empties here."""
    if st.session_state.get("session_id"):
        return st.session_state.session_id
    if mode == SINGLE_CHAT:
        return None  # one conversation per page load; it starts with the first question

    try:
        sessions = client.list_sessions()
    except Exception:
        return None

    if not sessions:
        return None

    # Prefer a session that already has a real title/preview.
    for session in sessions:
        preview = (session.get("preview") or "").strip()
        if preview and preview != "New chat":
            open_session(client, session["session_id"])
            return session["session_id"]

    open_session(client, sessions[0]["session_id"])
    return sessions[0]["session_id"]


def render_message(message: dict) -> None:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])


def render_sidebar(client: GlygenApiClient, mode: str) -> None:
    """Login mode: user, Log out, chats. browser_history: chats only. single_chat: none."""
    if mode == SINGLE_CHAT:
        return
    user = st.session_state.user
    with st.sidebar:
        if mode == LOGIN:
            st.write(f"**{user['first_name']} {user['last_name']}**")
            st.caption(f"@{user['username']}")
            if st.button("Log out", use_container_width=True):
                sign_out()
                st.rerun()

        if st.button("New chat", use_container_width=True):
            session = client.create_session()
            st.session_state.session_id = session["session_id"]
            st.session_state.messages = []
            st.rerun()

        st.subheader("Your chats")
        try:
            sessions = client.list_sessions()
        except Exception as exc:
            st.error(f"Could not load sessions: {exc}")
            sessions = []

        current_id = st.session_state.get("session_id")
        for session in sessions:
            cols = st.columns([4, 1])
            label = session["preview"]
            if session["session_id"] == current_id:
                label = f"• {label}"
            with cols[0]:
                if st.button(
                    label,
                    key=f"chat_{session['session_id']}",
                    use_container_width=True,
                ):
                    open_session(client, session["session_id"])
                    st.rerun()
            with cols[1]:
                if st.button("🗑", key=f"del_{session['session_id']}", help="Delete chat"):
                    client.delete_session(session["session_id"])
                    if st.session_state.get("session_id") == session["session_id"]:
                        st.session_state.pop("session_id", None)
                        st.session_state.messages = []
                    st.rerun()


def render_chat(client: GlygenApiClient, mode: str) -> None:
    user = st.session_state.user

    if mode == LOGIN:
        st.title(f"Hello, {user['first_name']}!")
        # The internal backend URL (issue #43) is not shown to users.
        st.caption(f"Signed in as @{user['username']}")
    else:
        st.title("GlyGen Chatbot")
        st.caption("Ask a question about Essentials of Glycobiology.")

    render_sidebar(client, mode)

    session_id = resolve_session_id(client, mode)

    if session_id and "messages" not in st.session_state:
        load_history(client, session_id)

    messages = st.session_state.get("messages") or []
    if not session_id and mode != SINGLE_CHAT:
        st.info("Click **New chat** to start, or pick a chat in the sidebar.")
    else:
        for message in messages:
            render_message(message)

    if question := st.chat_input("Ask a question..."):
        if not session_id:
            session = client.create_session()
            session_id = session["session_id"]
            st.session_state.session_id = session_id
            st.session_state.messages = []

        with st.chat_message("user"):
            st.markdown(question)
        scroll_chat("question")

        with st.spinner("Thinking..."):
            try:
                result = client.chat(session_id, question)
            except Exception as exc:
                if blocked(exc):
                    show_blocked(exc)
                    st.rerun()
                st.error(f"Something went wrong: {exc}")
                st.stop()

        with st.chat_message("assistant"):
            st.markdown(result["answer"])

        load_history(client, session_id)
        st.session_state["scroll_to_answer"] = True
        st.rerun()

    if st.session_state.pop("scroll_to_answer", False):
        scroll_chat("answer")


def main() -> None:
    client = get_api_client()
    try:
        mode = get_access_mode(client)
    except Exception:
        st.title("GlyGen Chatbot")
        st.error("The chatbot is not available right now. Please try again in a few minutes.")
        return

    if mode == LOGIN:
        signed_in = ensure_signed_in(client)
    else:
        signed_in = ensure_browser_session(client)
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
            st.title("GlyGen Chatbot")
            st.error("The chatbot is not available right now. Please try again in a few minutes.")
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
