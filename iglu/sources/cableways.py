"""Cableway lines and stations from OpenStreetMap, cached in a local file for a week."""
import json
import time

import requests
import streamlit as st

from iglu.config import CACHE_DIR
from iglu.sources.overpass import overpass_elements

CABLEWAY_CACHE_FILE = CACHE_DIR / "cableways.json"
CABLEWAY_CACHE_MAX_AGE = 7 * 24 * 3600


def download_cableway_elements():
    """Station nodes and cable car / gondola / chairlift ways in a box around Switzerland."""
    bbox = "45.75,5.95,47.95,10.55"
    query = f"""
    [out:json][timeout:90];
    (
      node["aerialway"="station"]({bbox});
      way["aerialway"~"cable_car|gondola|chair_lift|mixed_lift"]({bbox});
    );
    out geom;
    """
    return overpass_elements(query)


@st.cache_data(show_spinner="Loading cableway network…")
def fetch_cableway_network():
    """Return (stations, lines, fetched_at). Uses a local file cache, refreshed weekly.

    If every Overpass endpoint fails, the last saved copy is used even if it is stale.
    """
    cached = None
    if CABLEWAY_CACHE_FILE.exists():
        try:
            cached = json.loads(CABLEWAY_CACHE_FILE.read_text(encoding="utf-8"))
        except ValueError:
            cached = None

    if cached and time.time() - cached["fetched_at"] < CABLEWAY_CACHE_MAX_AGE:
        return cached["stations"], cached["lines"], cached["fetched_at"]

    try:
        elements = download_cableway_elements()
    except (requests.RequestException, ValueError):
        if cached:
            return cached["stations"], cached["lines"], cached["fetched_at"]
        raise

    stations, lines = parse_cableway_elements(elements)
    fetched_at = time.time()
    CABLEWAY_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CABLEWAY_CACHE_FILE.write_text(
        json.dumps({"fetched_at": fetched_at, "stations": stations, "lines": lines}),
        encoding="utf-8",
    )
    return stations, lines, fetched_at


def parse_cableway_elements(elements):
    """Split Overpass elements into stations ({lat, lon, name, elevation}) and lines ([[lat, lon], …])."""
    stations = []
    lines = []

    for element in elements:
        tags = element.get("tags", {})

        if element.get("type") == "node" and tags.get("aerialway") == "station":
            elevation = tags.get("ele")
            try:
                elevation = float(elevation)
            except (TypeError, ValueError):
                elevation = None

            stations.append({
                "lat": element["lat"],
                "lon": element["lon"],
                "name": tags.get("name") or tags.get("name:de") or "Cableway station",
                "elevation": elevation,
            })

        elif element.get("type") == "way" and element.get("geometry"):
            lines.append([
                [point["lat"], point["lon"]]
                for point in element["geometry"]
                if "lat" in point and "lon" in point
            ])

    return stations, lines
