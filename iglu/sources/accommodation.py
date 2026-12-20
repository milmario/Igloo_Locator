"""Places to stay: swisstopo winter accommodations plus OpenStreetMap hotels, huts and hostels.

Both are downloaded for all of Switzerland and cached in one file for 30 days.
Winter opening times and free beds are not known from either source.
"""
import json
import time

import numpy as np
import requests
import shapely
import streamlit as st
from shapely import STRtree

from iglu.config import (
    ACCOMMODATION_DUPLICATE_M,
    CACHE_DIR,
    HTTP_HEADERS,
    IDENTIFY_URL,
    TOP_ACCOMMODATION_M,
)
from iglu.geo import LV95_TO_WGS84, WGS84_TO_LV95
from iglu.sources.overpass import overpass_elements

ACCOMMODATION_CACHE_FILE = CACHE_DIR / "accommodations.json"
ACCOMMODATION_CACHE_MAX_AGE = 30 * 24 * 3600
WINTER_ACCOMMODATION_LAYER = "ch.swisstopo.unterkuenfte-winter"

# OSM `tourism=*` values that count as a place to stay, with the label shown in the app.
OSM_ACCOMMODATION_TYPES = {
    "hotel": "Hotel",
    "guest_house": "Guest house",
    "hostel": "Hostel",
    "motel": "Motel",
    "chalet": "Holiday chalet",
    "apartment": "Holiday apartment",
    "alpine_hut": "Mountain hut",
    "wilderness_hut": "Unstaffed shelter",
}


def download_osm_accommodations():
    """OpenStreetMap places to stay in Switzerland (hotels, huts, hostels, …) as plain dicts."""
    types = "|".join(OSM_ACCOMMODATION_TYPES)
    query = f"""
    [out:json][timeout:150];
    area["ISO3166-1"="CH"][admin_level=2]->.ch;
    nwr["tourism"~"^({types})$"](area.ch);
    out center tags;
    """
    items = []
    for element in overpass_elements(query, timeout=200):
        point = element if "lat" in element else element.get("center")
        if not point:
            continue
        tags = element.get("tags", {})
        items.append({
            "name": tags.get("name") or tags.get("name:de") or tags.get("name:fr") or "Unnamed",
            "kind": OSM_ACCOMMODATION_TYPES.get(tags.get("tourism"), "Accommodation"),
            "source": "OpenStreetMap",
            "lat": point["lat"],
            "lon": point["lon"],
            "website": tags.get("website") or tags.get("contact:website"),
        })
    return items


def download_swisstopo_accommodations():
    """All swisstopo winter accommodations, paged through the identify service (200 per page)."""
    items, seen, offset = [], set(), 0
    while True:
        response = requests.get(
            IDENTIFY_URL,
            params={
                "geometryType": "esriGeometryEnvelope",
                "geometry": "2480000,1070000,2840000,1300000",
                "layers": f"all:{WINTER_ACCOMMODATION_LAYER}",
                "sr": 2056,
                "returnGeometry": "true",
                "geometryFormat": "geojson",
                "tolerance": 0,
                "limit": 200,
                "offset": offset,
            },
            headers=HTTP_HEADERS,
            timeout=60,
        )
        response.raise_for_status()
        results = response.json().get("results", [])
        new = [feature for feature in results if feature["id"] not in seen]
        for feature in new:
            seen.add(feature["id"])
            x, y = feature["geometry"]["coordinates"][:2]
            lon, lat = LV95_TO_WGS84.transform(x, y)
            items.append({
                "name": feature["properties"].get("name") or "Unnamed",
                "kind": "Winter accommodation",
                "source": "swisstopo",
                "lat": lat,
                "lon": lon,
                "website": None,  # the SAC links in this layer are not used (no permission)
            })
        if len(results) < 200 or not new:
            return items
        offset += 200


def drop_duplicate_accommodations(official, osm):
    """OSM entries within ACCOMMODATION_DUPLICATE_M of a swisstopo entry are treated as the same place."""
    if not official or not osm:
        return official + osm
    ox, oy = WGS84_TO_LV95.transform([item["lon"] for item in official], [item["lat"] for item in official])
    tree = STRtree(shapely.points(ox, oy))
    xs, ys = WGS84_TO_LV95.transform([item["lon"] for item in osm], [item["lat"] for item in osm])
    duplicate_index, _ = tree.query(
        shapely.points(xs, ys), predicate="dwithin", distance=ACCOMMODATION_DUPLICATE_M
    )
    duplicates = set(duplicate_index.tolist())
    return official + [item for index, item in enumerate(osm) if index not in duplicates]


@st.cache_data(show_spinner="Loading accommodation data…")
def fetch_accommodations():
    """Return (accommodations, fetched_at, failed_sources). File cache, refreshed monthly.

    A stale copy is used if a download fails. Without any copy, whatever loaded is returned
    but not saved, so the next start retries.
    """
    cached = None
    if ACCOMMODATION_CACHE_FILE.exists():
        try:
            cached = json.loads(ACCOMMODATION_CACHE_FILE.read_text(encoding="utf-8"))
        except ValueError:
            cached = None
    if cached and time.time() - cached["fetched_at"] < ACCOMMODATION_CACHE_MAX_AGE:
        return cached["items"], cached["fetched_at"], []

    results, failed = {}, []
    for name, download in (("swisstopo", download_swisstopo_accommodations), ("OpenStreetMap", download_osm_accommodations)):
        try:
            results[name] = download()
        except (requests.RequestException, ValueError, KeyError):
            failed.append(name)
    if failed and cached:
        return cached["items"], cached["fetched_at"], []

    items = drop_duplicate_accommodations(results.get("swisstopo", []), results.get("OpenStreetMap", []))
    fetched_at = time.time()
    if not failed:
        ACCOMMODATION_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        ACCOMMODATION_CACHE_FILE.write_text(
            json.dumps({"fetched_at": fetched_at, "items": items}, ensure_ascii=False), encoding="utf-8"
        )
    return items, fetched_at, failed


@st.cache_resource(show_spinner=False)
def accommodation_index(fetched_at):
    """LV95 coordinates of all accommodations. `fetched_at` is only a cache key."""
    items = fetch_accommodations()[0]
    xs, ys = WGS84_TO_LV95.transform([item["lon"] for item in items], [item["lat"] for item in items])
    return items, np.asarray(xs), np.asarray(ys)


def accommodations_at(fetched_at, lat, lon, radius_m=TOP_ACCOMMODATION_M):
    """Accommodations within radius_m (straight line) of a point, nearest first, with distance_m."""
    items, xs, ys = accommodation_index(fetched_at)
    if not items:
        return []
    easting, northing = WGS84_TO_LV95.transform(lon, lat)
    distance = np.hypot(xs - easting, ys - northing)
    near = np.flatnonzero(distance <= radius_m)
    found = [dict(items[index], distance_m=float(distance[index])) for index in near]
    found.sort(key=lambda item: item["distance_m"])
    return found


@st.cache_data(ttl=7 * 24 * 3600, show_spinner=False)
def winter_accommodations_near(lat, lon, radius_km):
    """swisstopo winter accommodations within radius_km (straight line), nearest first.

    Asks the identify service directly (used by the details panel).
    Returns (accommodations, truncated). The identify service returns at most 200 features.
    """
    if radius_km == 0:
        return [], False
    easting, northing = WGS84_TO_LV95.transform(lon, lat)
    radius_m = radius_km * 1000
    response = requests.get(
        IDENTIFY_URL,
        params={
            "geometryType": "esriGeometryEnvelope",
            "geometry": f"{easting - radius_m},{northing - radius_m},{easting + radius_m},{northing + radius_m}",
            "layers": f"all:{WINTER_ACCOMMODATION_LAYER}",
            "sr": 2056,
            "returnGeometry": "true",
            "geometryFormat": "geojson",
            "tolerance": 0,
            "limit": 200,
        },
        headers=HTTP_HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    results = response.json().get("results", [])

    accommodations = []
    for feature in results:
        x, y = feature["geometry"]["coordinates"][:2]
        distance_m = ((x - easting) ** 2 + (y - northing) ** 2) ** 0.5
        if distance_m <= radius_m:
            hut_lon, hut_lat = LV95_TO_WGS84.transform(x, y)
            accommodations.append({
                "name": feature["properties"].get("name") or "Unnamed",
                "lat": hut_lat,
                "lon": hut_lon,
                "distance_m": distance_m,
            })

    accommodations.sort(key=lambda item: item["distance_m"])
    return accommodations, len(results) >= 200
