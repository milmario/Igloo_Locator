"""OpenStreetMap data through the Overpass API, with fallback mirrors."""
import requests

from iglu.config import HTTP_HEADERS

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)


def overpass_elements(query, timeout=120):
    """Run an Overpass query, trying each mirror in turn. Returns the element list."""
    last_error = None
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            # Overpass rejects the default python-requests User-Agent with 406.
            response = requests.post(
                endpoint,
                data={"data": query},
                headers=HTTP_HEADERS,
                timeout=timeout,
            )
            response.raise_for_status()
            return response.json().get("elements", [])
        except (requests.RequestException, ValueError) as error:
            last_error = error
    raise last_error
