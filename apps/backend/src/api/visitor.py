"""The visitor's network address, for the request limit and the log files.

The backend itself only sees React's web server or Streamlit. Both send ``X-Forwarded-For``: the
addresses that a request came through, the last one being whom they saw themselves. If that is a
web server in front of the chatbot, the one before it counts, and so on. A web server on the same
computer is known by the address of Docker's gateway; one on another computer by TRUSTED_PROXIES.
Whole private networks are not trusted: visitors on a campus have such addresses too. What a visitor
writes into the header stands further to the left and is not reached, so it changes nothing.
"""

import logging
import os
import struct
from contextvars import ContextVar
from functools import lru_cache
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network

logger = logging.getLogger("api.visitor")

THIS_COMPUTER = "127.0.0.0/8 ::1"

# Kept per request; also known in the thread that answers it.
visitor_ip: ContextVar[str] = ContextVar("visitor_ip", default="-")


class VisitorIP:
    """ASGI middleware: remembers the address while a request is handled."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            sent = [v.decode("latin-1") for k, v in scope["headers"] if k == b"x-forwarded-for"]
            # Not reset afterwards: every request has its own context, and errors are logged later.
            visitor_ip.set(_visitor(",".join(sent)) or _address((scope.get("client") or ("",))[0]) or "-")
        await self.app(scope, receive, send)


def known_address() -> str | None:
    """What stands for this visitor's network; None if only a web server's address is known, which
    all visitors would share. An IPv6 visitor has a whole /64 network to choose addresses from."""
    address = _address(visitor_ip.get())
    if address is None or _is_proxy(address):
        return None
    if isinstance(ip_address(address), IPv6Address):
        return str(ip_network(f"{address}/64", strict=False))
    return address


def _visitor(chain: str) -> str | None:
    found = None
    for part in reversed(chain.split(",")):
        address = _address(part.strip())
        if address is None:
            break  # nothing before this can be believed
        found = address
        if not _is_proxy(address):
            break
    return found


def _is_proxy(address: str) -> bool:
    ip = ip_address(address)
    setting = os.getenv("TRUSTED_PROXIES", "")
    return any(ip in network for network in _networks(f"{THIS_COMPUTER} {_gateway()} {setting}"))


@lru_cache
def _gateway(routes: str = "/proc/net/route", in_docker: str = "/.dockerenv") -> str:
    """The address under which containers see the server they run on; empty outside of Docker."""
    if not os.path.exists(in_docker):
        return ""
    try:
        with open(routes) as file:
            for line in file.readlines()[1:]:
                _, destination, gateway, *_ = line.split()
                if destination == "00000000":
                    return str(IPv4Address(struct.pack("<L", int(gateway, 16))))
    except (OSError, ValueError):
        logger.warning("Could not read the address of Docker's gateway.")
    return ""


@lru_cache
def _networks(names: str) -> tuple[IPv4Network | IPv6Network, ...]:
    networks = []
    for name in names.replace(",", " ").split():
        try:
            networks.append(ip_network(name, strict=False))
        except ValueError:
            logger.warning("TRUSTED_PROXIES: %r is not an address or network.", name)
    return tuple(networks)


def _address(text: str) -> str | None:
    """The address in its usual form; None for anything else, which has no place in the log."""
    try:
        ip = ip_address(text.partition("%")[0])
    except ValueError:
        return None
    return str(getattr(ip, "ipv4_mapped", None) or ip)
