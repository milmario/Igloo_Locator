"""Terrain heights from the swisstopo height service, cached per point in a local file."""
import json
from concurrent.futures import ThreadPoolExecutor

import requests

from iglu.config import CACHE_DIR, HTTP_HEADERS
from iglu.geo import WGS84_TO_LV95

HEIGHT_URL = "https://api3.geo.admin.ch/rest/services/height"
HEIGHT_CACHE_FILE = CACHE_DIR / "station_heights.json"


def height_key(lat, lon):
    return f"{lat:.6f},{lon:.6f}"


def lookup_heights(points):
    """swisstopo terrain heights (m) for (lat, lon) points, cached in a local file.

    Returns {height_key: height or None}. Failed lookups are not saved, so they are retried later.
    """
    cache = {}
    if HEIGHT_CACHE_FILE.exists():
        try:
            cache = json.loads(HEIGHT_CACHE_FILE.read_text(encoding="utf-8"))
        except ValueError:
            cache = {}

    missing = [point for point in points if height_key(*point) not in cache]

    def fetch_one(point):
        easting, northing = WGS84_TO_LV95.transform(point[1], point[0])
        try:
            response = requests.get(
                HEIGHT_URL,
                params={"easting": round(easting, 1), "northing": round(northing, 1), "sr": 2056},
                headers=HTTP_HEADERS,
                timeout=20,
            )
            response.raise_for_status()
            return point, float(response.json()["height"])
        except (requests.RequestException, ValueError, KeyError, TypeError):
            return point, None

    if missing:
        with ThreadPoolExecutor(max_workers=8) as pool:
            for point, height in pool.map(fetch_one, missing):
                if height is not None:
                    cache[height_key(*point)] = height
        HEIGHT_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        HEIGHT_CACHE_FILE.write_text(json.dumps(cache), encoding="utf-8")

    return {height_key(*point): cache.get(height_key(*point)) for point in points}
