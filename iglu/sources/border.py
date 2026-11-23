"""Swiss national boundary (swisstopo swissBOUNDARIES3D), downloaded once and kept."""
import json

import requests
import shapely
import shapely.geometry
import streamlit as st

from iglu.config import CACHE_DIR, HTTP_HEADERS

SWISS_BORDER_URL = (
    "https://api3.geo.admin.ch/rest/services/api/MapServer/"
    "ch.swisstopo.swissboundaries3d-land-flaeche.fill/CH"
)
SWISS_BORDER_CACHE_FILE = CACHE_DIR / "swiss_border.geojson"


@st.cache_resource(show_spinner=False)
def swiss_border():
    """Swiss national boundary (swisstopo swissBOUNDARIES3D) as a prepared shapely geometry, WGS84."""
    if SWISS_BORDER_CACHE_FILE.exists():
        geometry = json.loads(SWISS_BORDER_CACHE_FILE.read_text(encoding="utf-8"))
    else:
        response = requests.get(
            SWISS_BORDER_URL,
            params={"geometryFormat": "geojson", "sr": 4326},
            headers=HTTP_HEADERS,
            timeout=60,
        )
        response.raise_for_status()
        geometry = response.json()["feature"]["geometry"]
        SWISS_BORDER_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        SWISS_BORDER_CACHE_FILE.write_text(json.dumps(geometry), encoding="utf-8")

    border = shapely.geometry.shape(geometry)
    shapely.prepare(border)
    return border
