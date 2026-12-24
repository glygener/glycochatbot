"""Register page — open manually at /register (not linked from login). Only in login mode;
in the sign-in-free modes it sends the browser to the home page."""

from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from browser_auth import ensure_signed_in, remember_registration, user_agent
from client import GlygenApiClient, error_text

for parent in [Path(__file__).resolve().parent, *Path(__file__).resolve().parents]:
    env_file = parent / ".env"
    if env_file.exists():
        load_dotenv(env_file)
        break

st.set_page_config(page_title="Register · GlyGen Chatbot", page_icon="🧬", layout="centered")


def get_api_client() -> GlygenApiClient:
    # One client per browser tab: the client holds that tab's access token.
    if "api_client" not in st.session_state:
        st.session_state.api_client = GlygenApiClient()
    return st.session_state.api_client


client = get_api_client()
try:
    mode = client.access_mode()["mode"]
except Exception:
    mode = "login"  # the form below reports the error if the API is down
if mode != "login":
    # No accounts in the sign-in-free modes: /register is not a page there.
    st.switch_page("app.py")

try:
    signed_in = ensure_signed_in(client)
except Exception as exc:
    st.error(error_text(exc))
    st.stop()

st.title("Create an account")
st.caption("Choose a unique username. You can sign in with that username on the home page.")

with st.form("register_form"):
    first_name = st.text_input("First name")
    last_name = st.text_input("Last name")
    email = st.text_input("Email (Gmail)")
    username = st.text_input("Username (unique)")
    submitted = st.form_submit_button("Create account", use_container_width=True)

if submitted:
    try:
        result = client.register(
            first_name=first_name.strip(),
            last_name=last_name.strip(),
            username=username.strip(),
            email=email.strip() or None,
            # Lets the API refuse a blocked browser here too, not only at sign-in.
            browser_id=st.session_state.get("browser_id"),
            user_agent=user_agent(),
        )
    except Exception as exc:
        st.error(error_text(exc))
    else:
        remember_registration(result)
        st.success("Account created. You are signed in — open the Home page to chat.")
        st.rerun()

if st.session_state.get("access_token") and st.session_state.get("user"):
    user = st.session_state.user
    st.info(f"Signed in as @{user['username']}. Go to **Home** to use the chatbot.")
