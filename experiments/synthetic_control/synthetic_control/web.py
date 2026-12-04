"""Minimal HTTP GET with gzip support and retries for transient errors."""

import gzip
import logging
import time
import zlib
from http.client import HTTPResponse, IncompleteRead
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

LOGGER = logging.getLogger(__name__)

# Google APIs only compress responses if the user agent contains "gzip". Large
# uncompressed responses tend to get truncated in transit.
USER_AGENT = "python-urllib (gzip)"
RETRY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


def _read_body(response: HTTPResponse) -> bytes:
    compressed = response.headers.get("Content-Encoding") == "gzip"
    try:
        body = response.read()
    except IncompleteRead as exc:
        # Connections sometimes drop just before the end of a chunked response.
        # A gzip stream carries its own length and checksum, so if what arrived
        # decompresses without error, nothing is missing.
        if not compressed:
            raise
        try:
            return gzip.decompress(exc.partial)
        except (EOFError, gzip.BadGzipFile, zlib.error):
            raise exc from None
    return gzip.decompress(body) if compressed else body


def get(
    url: str,
    headers: dict[str, str] | None = None,
    *,
    timeout: float = 60.0,
    max_attempts: int = 8,
) -> bytes:
    """Return the (decompressed) response body; raise HTTPError on HTTP errors."""

    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Encoding": "gzip",
            **(headers or {}),
        },
    )

    for attempt in range(1, max_attempts + 1):
        try:
            with urlopen(request, timeout=timeout) as response:
                return _read_body(response)
        except HTTPError as exc:
            if exc.code not in RETRY_STATUS_CODES or attempt == max_attempts:
                raise
            error: Exception = exc
        except (IncompleteRead, URLError, ConnectionError, TimeoutError) as exc:
            if attempt == max_attempts:
                raise
            error = exc

        delay = min(2 ** (attempt - 1), 30)
        LOGGER.warning("GET <%s> failed (%r), retrying in %d s", url, error, delay)
        time.sleep(delay)

    raise AssertionError("unreachable")
