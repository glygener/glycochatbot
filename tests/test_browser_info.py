import pytest

from session.browser_info import MAX_LENGTH, describe_browser

MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "


@pytest.mark.parametrize("agent, summary", [
    (MAC + "Chrome/143.0.0.0 Safari/537.36", "Chrome 143, macOS, computer"),
    (MAC + "Version/26.1 Safari/605.1.15", "Safari 26, macOS, computer"),
    (IPHONE + "Version/26.1 Mobile/15E148 Safari/604.1", "Safari 26, iOS, phone"),
    (IPHONE + "CriOS/143.0.0.0 Mobile/15E148 Safari/604.1", "Chrome 143, iOS, phone"),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
     "Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0", "Edge 143, Windows, computer"),
    ("Mozilla/5.0 (X11; Linux x86_64; rv:146.0) Gecko/20100101 Firefox/146.0",
     "Firefox 146, Linux, computer"),
    ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) "
     "Chrome/143.0.0.0 Mobile Safari/537.36", "Chrome 143, Android, phone"),
    ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) "
     "Chrome/143.0.0.0 Safari/537.36", "Chrome 143, Android, tablet"),
    ("curl/8.7.1", "Unknown browser, unknown system, unknown device"),
])
def test_summary_and_raw_text(agent, summary):
    assert describe_browser(agent) == f"{summary} | {agent}"


def test_missing_long_and_unsafe_text():
    assert describe_browser(None) is None and describe_browser("  ") is None
    assert len(describe_browser("x" * 5000)) == MAX_LENGTH
    assert "\x00" not in describe_browser("bad\x00agent")
