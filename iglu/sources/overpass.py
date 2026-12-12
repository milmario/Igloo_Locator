"""OpenStreetMap data through the Overpass API, with fallback mirrors."""
import re
import time
from urllib.parse import urlparse

import requests

from iglu.config import HTTP_HEADERS

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)
# The public servers are often busy for a moment (429, 504, timeouts), so after every mirror
# failed, wait and try them all once more.
OVERPASS_ROUNDS = 2
OVERPASS_RETRY_PAUSE_S = 15


class OverpassError(requests.RequestException):
    """Every Overpass server failed. The message names each server and why."""


def overpass_elements(query, timeout=120):
    """Run an Overpass query, trying each mirror in turn. Returns the element list."""
    failures = {}
    for round_number in range(OVERPASS_ROUNDS):
        if round_number:
            time.sleep(OVERPASS_RETRY_PAUSE_S)
        for endpoint in OVERPASS_ENDPOINTS:
            try:
                return _query(endpoint, query, timeout)
            except (requests.RequestException, ValueError) as error:
                failures[urlparse(endpoint).hostname] = _reason(error, timeout)
    raise OverpassError(
        "No OpenStreetMap (Overpass) server answered: "
        + "; ".join(f"{host}: {reason}" for host, reason in failures.items())
    )


def _query(endpoint, query, timeout):
    # Overpass rejects the default python-requests User-Agent with 406.
    response = requests.post(endpoint, data={"data": query}, headers=HTTP_HEADERS, timeout=timeout)
    response.raise_for_status()
    try:
        return response.json()["elements"]
    except (ValueError, KeyError):
        # Overpass reports errors as an HTML page with status 200.
        found = re.search(r"Error</strong>:\s*([^<]+)|Error:\s*([^<\n]+)", response.text)
        message = (found.group(1) or found.group(2)).strip() if found else "answer was not JSON"
        raise ValueError(f"server error ({message})") from None


def _reason(error, timeout):
    if isinstance(error, requests.Timeout):
        return f"no answer within {timeout} s"
    if isinstance(error, requests.HTTPError) and error.response is not None:
        code = error.response.status_code
        return {429: "too many requests (429)", 504: "server busy (504)"}.get(code, f"HTTP {code}")
    if isinstance(error, requests.ConnectionError):
        return "could not connect"
    return str(error)
