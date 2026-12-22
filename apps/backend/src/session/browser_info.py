"""Text for ``browser_uuids.browser_info``: a short summary plus the raw User-Agent.

Example: ``Chrome 143, macOS, computer | Mozilla/5.0 (Macintosh; ...``. The User-Agent is
sent by the browser and can be faked, so it is only a hint for administrators. Browsers no
longer report the exact system version (macOS always says 10_15_7), so it is left out.
"""

import re

MAX_LENGTH = 500  # size of the browser_info column

# Order matters: Edge, Opera and Samsung also say "Chrome", and Chrome also says "Safari".
_BROWSERS = (
    ("Edge", r"\b(?:Edg|EdgA|EdgiOS)/(\d+)"),
    ("Opera", r"\b(?:OPR|OPT)/(\d+)"),
    ("Samsung Internet", r"\bSamsungBrowser/(\d+)"),
    ("Firefox", r"\b(?:Firefox|FxiOS)/(\d+)"),
    ("Chrome", r"\b(?:Chrome|CriOS)/(\d+)"),
    ("Safari", r"\bVersion/(\d+)\S* .*Safari/"),
)
_SYSTEMS = (
    ("iPhone", "iOS"), ("iPad", "iPadOS"), ("Android", "Android"), ("Windows", "Windows"),
    ("CrOS", "ChromeOS"), ("Macintosh", "macOS"), ("Linux", "Linux"),
)


def describe_browser(user_agent: str | None) -> str | None:
    """Text to store for a User-Agent, or None when there is none."""
    text = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", user_agent or "").split())
    if not text:
        return None
    browser = "Unknown browser"
    for name, pattern in _BROWSERS:
        match = re.search(pattern, text)
        if match:
            browser = f"{name} {match.group(1)}"
            break
    system = next((label for token, label in _SYSTEMS if token in text), "unknown system")
    if system == "iPadOS" or (system == "Android" and "Mobile" not in text):
        device = "tablet"
    elif system in ("iOS", "Android"):
        device = "phone"
    else:
        device = "computer" if system != "unknown system" else "unknown device"
    return f"{browser}, {system}, {device} | {text}"[:MAX_LENGTH]
