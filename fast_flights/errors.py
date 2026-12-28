"""Typed errors for pages that did not contain a usable answer.

"No flights" is not an error: it is an empty result with
``diagnostics.status == "empty"``. Everything here means that Google's answer
could not be read, so the caller must not report that there are no flights.
"""
from __future__ import annotations

import html as _html
import re
from urllib.parse import urlsplit

from .model import ResponseDiagnostics

INVALID_SEARCH = 3
REFUSED = 13

_TITLE = re.compile(r"<title[^>]*>(.*?)(?:</title>|$)", re.IGNORECASE | re.DOTALL)
_TITLE_LIMIT = 80


class FastFlightsError(Exception):
    """Base class. ``diagnostics`` describes the response, when there was one."""

    def __init__(self, message: str = "", *, diagnostics: ResponseDiagnostics | None = None):
        super().__init__(message)
        self.diagnostics = diagnostics


class ChallengeError(FastFlightsError, ValueError):
    """Google asked for a bot check instead of answering. Slow down and retry later."""


class PageFetchError(FastFlightsError, RuntimeError):
    """The page came back with an error, including rate limiting (HTTP 429/403)."""


class PageFormatError(FastFlightsError, ValueError):
    """The page loaded, but its flight data is missing or has a new layout."""


class SelectionDecodeError(FastFlightsError, ValueError):
    """The chosen outbound flight could not be read from ``select_data``."""


def page_title(html: str | None) -> str:
    """The page's title, shortened so that it is safe to put in a message."""
    match = _TITLE.search((html or "")[:20_000])
    if match is None:
        return ""
    return " ".join(_html.unescape(match.group(1)).split())[:_TITLE_LIMIT]


def _with_title(message: str, html: str | None) -> str:
    title = page_title(html)
    return f"{message} Page title: {title!r}." if title else message


def _is_challenge_url(url: str | None) -> bool:
    if not url:
        return False
    try:
        path = urlsplit(str(url)).path
    except ValueError:
        return False
    return "/sgsync" in path or "/sorry/" in path


def google_error_code(value: object) -> int | None:
    """The code in Google's ``[13, null, [["type.googleapis.com/…ErrorResponse", …]]]``.

    Google also sends the code on its own, as ``[13]``. Only the codes that mean
    something here are accepted in that form.
    """
    if type(value) is list and len(value) == 1:
        return value[0] if type(value[0]) is int and value[0] in (INVALID_SEARCH, REFUSED) else None
    try:
        if type(value[0]) is int and value[2][0][0].endswith(".ErrorResponse"):
            return value[0]
    except (IndexError, TypeError, KeyError, AttributeError):
        pass
    return None


def check_page_response(status_code: int, final_url: str | None, html: str | None) -> None:
    """Raise if a Google Flights response is not a results page.

    The built-in client calls this. A custom ``Integration`` that knows the
    status code and the URL it ended up on can call it too, so that bot checks
    and rate limits are told apart from "no flights".
    """
    if _is_challenge_url(final_url):
        raise ChallengeError(
            _with_title("Google Flights asked for a bot check instead of showing results.", html),
            diagnostics=ResponseDiagnostics(status="challenged", http_status=status_code),
        )
    if status_code != 200:
        blocked = status_code in (403, 429)
        raise PageFetchError(
            _with_title(
                f"Google Flights returned HTTP {status_code}."
                + (" The request may have been blocked or rate-limited." if blocked else ""),
                html,
            ),
            diagnostics=ResponseDiagnostics(
                status="blocked" if blocked else "http_error", http_status=status_code
            ),
        )
