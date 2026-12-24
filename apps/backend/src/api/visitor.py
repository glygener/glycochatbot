"""The visitor's IP address, for the log files.

The backend itself only sees React's web server or Streamlit; both send the address of the visitor
in the header ``X-Real-IP``. The header can be believed because the API is not reachable from
other computers, and React's web server replaces one that a visitor sends.
"""

from contextvars import ContextVar
from ipaddress import ip_address

# Kept per request; also known in the thread that answers it.
visitor_ip: ContextVar[str] = ContextVar("visitor_ip", default="-")


class VisitorIP:
    """ASGI middleware: remembers the address while a request is handled."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            sent = dict(scope["headers"]).get(b"x-real-ip", b"").decode("latin-1").strip()
            # Not reset afterwards: every request has its own context, and errors are logged later.
            visitor_ip.set(_address(sent) or _address((scope.get("client") or ("",))[0]) or "-")
        await self.app(scope, receive, send)


def _address(text: str) -> str | None:
    """The address in its usual form; None for anything else, which has no place in the log."""
    try:
        return str(ip_address(text.partition("%")[0]))
    except ValueError:
        return None
