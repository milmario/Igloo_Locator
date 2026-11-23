import datetime
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import folium
import numpy as np
import requests
import streamlit as st
import streamlit.components.v1 as components
from folium.plugins import HeatMap
from PIL import Image
import shapely
import shapely.geometry
from pyproj import Transformer
from shapely import Polygon, STRtree
from streamlit_folium import st_folium

st.set_page_config(page_title="IgluDashboard", layout="wide")

SWISS_BOUNDS = [[45.75, 5.95], [47.95, 10.55]]
SWISSTOPO_TILE_URL = (
    "https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.pixelkarte-farbe/"
    "default/current/3857/{z}/{x}/{y}.jpeg"
)
SNOW_DEPTH_URL = (
    "https://data.geo.admin.ch/ch.meteoschweiz.messwerte-schneehoehe-"
    "automatisch-10min/ch.meteoschweiz.messwerte-schneehoehe-"
    "automatisch-10min_en.json"
)
SLF_IMIS_STATIONS_URL = "https://measurement-api.slf.ch/public/api/imis/stations"
SLF_DAILY_SNOW_URL = "https://measurement-api.slf.ch/public/api/imis/daily-snow"
OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)
CACHE_DIR = Path(__file__).parent / "cache"
CABLEWAY_CACHE_FILE = CACHE_DIR / "cableways.json"
CABLEWAY_CACHE_MAX_AGE = 7 * 24 * 3600
SWISS_BORDER_URL = (
    "https://api3.geo.admin.ch/rest/services/api/MapServer/"
    "ch.swisstopo.swissboundaries3d-land-flaeche.fill/CH"
)
SWISS_BORDER_CACHE_FILE = CACHE_DIR / "swiss_border.geojson"
HEIGHT_URL = "https://api3.geo.admin.ch/rest/services/height"
HEIGHT_CACHE_FILE = CACHE_DIR / "station_heights.json"
GRID_CACHE_DIR = CACHE_DIR / "grids"
ACCOMMODATION_CACHE_FILE = CACHE_DIR / "accommodations.json"
ACCOMMODATION_CACHE_MAX_AGE = 30 * 24 * 3600
TOP_ACCOMMODATION_M = 300
ACCOMMODATION_DUPLICATE_M = 100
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
IDENTIFY_URL = "https://api3.geo.admin.ch/rest/services/api/MapServer/identify"
AVALANCHE_BULLETIN_URL = "https://aws.slf.ch/api/bulletin/caaml/en/geojson"
DANGER_LEVELS = {"low": 1, "moderate": 2, "considerable": 3, "high": 4, "very_high": 5}
DANGER_NAMES = {1: "low", 2: "moderate", 3: "considerable", 4: "high", 5: "very high"}
# Lower limits (cm) of the MeteoSwiss snow-height classes.
SNOW_BANDS = [5, 20, 50, 80, 120, 200, 300, 400]
CANDIDATE_SPACING_M = 250
STEEP_EXCLUSION_M = 50
STEEP_CONTEXT_M = 150
TOP_CANDIDATES = 10
# Inline SVG igloo (snow dome, ice-block joints, dark entrance); no external image needed.
IGLOO_ICON_HTML = (
    '<svg width="30" height="24" viewBox="0 0 30 24" xmlns="http://www.w3.org/2000/svg" '
    'style="filter:drop-shadow(0 1px 2px rgba(0,0,0,.7))">'
    '<path d="M2 22 A13 13 0 0 1 28 22 Z" fill="#F8FAFC" stroke="#0C4A6E" stroke-width="1.6"/>'
    '<g stroke="#7DB9DE" stroke-width="1" fill="none">'
    '<path d="M3.4 18.5 H26.6 M5.2 14.5 H24.8 M9.4 10.5 H20.6"/>'
    '<path d="M8 18.5 V22 M22 18.5 V22 M10 14.5 V18.5 M20 14.5 V18.5 '
    'M12 10.5 V14.5 M18 10.5 V14.5"/>'
    "</g>"
    '<path d="M11.5 22 V19 A3.5 3.5 0 0 1 18.5 19 V22 Z" fill="#0C4A6E"/>'
    "</svg>"
)
# Same igloo with an amber bed badge: accommodation at the top station.
IGLOO_WITH_BED_ICON_HTML = (
    '<div style="position:relative;width:30px;height:24px">'
    + IGLOO_ICON_HTML
    + '<svg width="14" height="14" viewBox="0 0 14 14" xmlns="http://www.w3.org/2000/svg" '
    'style="position:absolute;right:-6px;top:-6px">'
    '<circle cx="7" cy="7" r="6.3" fill="#F59E0B" stroke="#0F172A" stroke-width="1.2"/>'
    '<path d="M3 4 V10 M3 8 H11 V10 M3 6.6 H5.6 M6.4 6.6 H11 V8" stroke="#0F172A" '
    'stroke-width="1.3" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    "</svg></div>"
)
HTTP_HEADERS = {"User-Agent": "IgluDashboard/0.1 (local Streamlit app)"}
UNNAMED_STATION_NAMES = {"Cableway station", "Unnamed cableway station"}
COORDINATE_TRANSFORMER =Transformer.from_crs("EPSG:2056", "EPSG:4326", always_xy=True)
LV03_TO_WGS84 = Transformer.from_crs("EPSG:21781", "EPSG:4326", always_xy=True)
WGS84_TO_LV03 = Transformer.from_crs("EPSG:4326", "EPSG:21781", always_xy=True)
WGS84_TO_LV95 = Transformer.from_crs("EPSG:4326", "EPSG:2056", always_xy=True)
STATION_MATCH_KM = 1.0

METEO_SNOW_MINIMUMS = {
    "cdffcd": 5,
    "99f0b2": 20,
    "53bd9f": 50,
    "3296b4": 80,
    "0570b0": 120,
    "05508c": 200,
    "610333": 300,
    "4d000f": 400,
}


@st.cache_data(show_spinner=False)
def fetch_snow_depth():
    response = requests.get(SNOW_DEPTH_URL, timeout=20)
    response.raise_for_status()
    return response.json()


@st.cache_data(show_spinner=False)
def fetch_slf_snow():
    stations_response = requests.get(SLF_IMIS_STATIONS_URL, timeout=20)
    stations_response.raise_for_status()
    snow_response = requests.get(
        SLF_DAILY_SNOW_URL,
        params={"period_in_days": 1},
        timeout=20,
    )
    snow_response.raise_for_status()
    return stations_response.json(), snow_response.json()


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_meteo_snow_map():
    host = "https://www.meteoschweiz.admin.ch"
    product = "product/output/snow/maps/heights"

    versions = requests.get(f"{host}/{product}/versions.json", timeout=20)
    versions.raise_for_status()
    version = versions.json()["currentVersionDirectory"]

    animation = requests.get(
        f"{host}/{product}/{version}/de/animation.json",
        timeout=20,
    )
    animation.raise_for_status()
    animation_data = animation.json()

    picture = animation_data["map_images"][0]["pictures"][0]
    image_url = picture["url"]
    if image_url.startswith("/"):
        image_url = host + image_url

    image = requests.get(image_url, timeout=20)
    image.raise_for_status()
    return image.json(), animation_data


def snow_shape_to_lv03(shape, coords):
    """Decode one MeteoSwiss shape into a closed ring of LV03 metre coordinates."""
    i = shape["i"]
    j = shape["j"]
    ring = []

    for offset, value_char in enumerate(shape["o"]):
        u = int(value_char) / 10 + 0.05

        if i % 2 == 0:
            x_km = coords["x_min"] + (coords["x_max"] - coords["x_min"]) * (i / 2) / (coords["x_count"] - 1)
            y_km = coords["y_min"] + (coords["y_max"] - coords["y_min"]) * ((j - 1) / 2 + u) / (coords["y_count"] - 1)
        else:
            x_km = coords["x_min"] + (coords["x_max"] - coords["x_min"]) * ((i - 1) / 2 + u) / (coords["x_count"] - 1)
            y_km = coords["y_min"] + (coords["y_max"] - coords["y_min"]) * (j / 2) / (coords["y_count"] - 1)

        ring.append([1000 * x_km, 1000 * y_km])

        direction_index = 2 * offset
        if direction_index + 1 < len(shape["d"]):
            i += ord(shape["d"][direction_index]) - 77
            j += ord(shape["d"][direction_index + 1]) - 77

    if ring and ring[0] != ring[-1]:
        ring.append(ring[0])

    return ring


def snow_shape_to_wgs84(shape, coords):
    ring = snow_shape_to_lv03(shape, coords)
    if not ring:
        return ring
    xs, ys = zip(*ring)
    lons, lats = LV03_TO_WGS84.transform(xs, ys)
    return [[lon, lat] for lon, lat in zip(lons, lats)]


@st.cache_resource(show_spinner=False, max_entries=2 * len(SNOW_BANDS))
def snow_area_index(snow_timepoint, minimum_snow):
    """Spatial index of MeteoSwiss snow areas with at least `minimum_snow` cm, in LV03 metres.

    `snow_timepoint` is only a cache key so a newer snow map builds a new index.
    """
    image_data, _ = fetch_meteo_snow_map()
    polygons = []
    for area in image_data["areas"]:
        if METEO_SNOW_MINIMUMS.get(area["color"].lower(), 0) < minimum_snow:
            continue
        for shape_group in area["shapes"]:
            rings = [
                ring
                for ring in (snow_shape_to_lv03(shape, image_data["coords"]) for shape in shape_group)
                if len(ring) >= 4
            ]
            if rings:
                polygons.append(shapely.make_valid(Polygon(rings[0], rings[1:])))
    # Prepared geometries make point-in-polygon tests on these large outlines fast.
    shapely.prepare(polygons)
    return STRtree(polygons) if polygons else None


def points_in_tree(tree, x, y):
    """Boolean mask of points inside any geometry of an STRtree of prepared polygons.

    The tree only pre-selects by bounding box; the exact test runs per polygon with
    `contains_xy`, which uses the prepared geometry (much faster than a tree predicate
    on large outlines).
    """
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    inside = np.zeros(len(x), dtype=bool)
    point_index, geometry_index = tree.query(shapely.points(x, y))
    if len(point_index) == 0:
        return inside
    geometries = tree.geometries
    order = np.argsort(geometry_index, kind="stable")
    point_index, geometry_index = point_index[order], geometry_index[order]
    splits = np.flatnonzero(np.diff(geometry_index)) + 1
    for group_points, group_geometry in zip(np.split(point_index, splits), np.split(geometry_index, splits)):
        todo = group_points[~inside[group_points]]
        if len(todo):
            inside[todo] |= shapely.contains_xy(geometries[group_geometry[0]], x[todo], y[todo])
    return inside


def relevant_top_stations(top_stations, snow_timepoint, minimum_snow, radius_km):
    """Top stations with a qualifying snow area within `radius_km` (straight line)."""
    tree = snow_area_index(snow_timepoint, minimum_snow)
    if tree is None or not top_stations:
        return []

    xs, ys = WGS84_TO_LV03.transform(
        [station["lon"] for station in top_stations],
        [station["lat"] for station in top_stations],
    )
    points = shapely.points(xs, ys)
    (station_indices, _), distances = tree.query_nearest(
        points,
        max_distance=radius_km * 1000,
        return_distance=True,
        all_matches=False,
    )

    relevant = {}
    for station_index, distance in zip(station_indices, distances):
        if station_index not in relevant:
            relevant[station_index] = {**top_stations[station_index], "snow_distance_m": float(distance)}
    return list(relevant.values())


def meteoswiss_snow_geojson(image_data):
    features = []

    for area in image_data["areas"]:
        color = "#" + area["color"]
        minimum = METEO_SNOW_MINIMUMS.get(area["color"].lower(), 0)
        for shape_group in area["shapes"]:
            polygon = []
            for shape in shape_group:
                ring = snow_shape_to_wgs84(shape, image_data["coords"])
                if len(ring) >= 4:
                    polygon.append(ring)

            if polygon:
                features.append({
                    "type": "Feature",
                    "properties": {"color": color, "minimum": minimum},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": polygon,
                    },
                })

    return {"type": "FeatureCollection", "features": features}


def download_cableway_elements():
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


@st.cache_resource(show_spinner=False)
def swiss_border():
    """Swiss national boundary (swisstopo swissBOUNDARIES3D) as a prepared shapely geometry."""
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


def approximate_km(a, b):
    return (((a["lat"] - b["lat"]) * 111) ** 2 + ((a["lon"] - b["lon"]) * 76) ** 2) ** 0.5


def merge_duplicate_stations(tops):
    """Merge top stations that are the same place mapped twice in OpenStreetMap."""
    merged = []
    for station in sorted(tops, key=lambda s: -s["elevation"]):
        for kept in merged:
            distance_m = approximate_km(station, kept) * 1000
            same_name = station["name"] == kept["name"] and station["name"] not in UNNAMED_STATION_NAMES
            if distance_m <= 50 or (same_name and distance_m <= 500):
                kept["lines"].extend(station["lines"])
                kept["bottom_elevation"] = min(kept["bottom_elevation"], station["bottom_elevation"])
                break
        else:
            merged.append(station)
    return merged


@st.cache_data(show_spinner="Looking up cableway station heights from swisstopo (first run only)…")
def find_top_stations(cableways_fetched_at):
    """Find the upper station of every cableway inside Switzerland.

    Each line end is matched to the nearest OSM station within 1 km, or the line end
    itself is used when no station is mapped. Heights come from swisstopo, with the
    OSM `ele` tag as fallback. `cableways_fetched_at` is only a cache key.
    """
    stations, lines, _ = fetch_cableway_network()

    cell = 0.015  # degrees; ≥ 1 km in both directions at Swiss latitudes
    grid = {}
    for station in stations:
        key = (int(station["lat"] // cell), int(station["lon"] // cell))
        grid.setdefault(key, []).append(station)

    def nearest_station(lat, lon):
        row, col = int(lat // cell), int(lon // cell)
        best, best_km = None, STATION_MATCH_KM
        for d_row in (-1, 0, 1):
            for d_col in (-1, 0, 1):
                for station in grid.get((row + d_row, col + d_col), ()):
                    km = (((station["lat"] - lat) * 111) ** 2 + ((station["lon"] - lon) * 76) ** 2) ** 0.5
                    if km <= best_km:
                        best, best_km = station, km
        return best

    def end_station(point):
        station = nearest_station(*point)
        if station:
            return station
        return {"lat": point[0], "lon": point[1], "name": "Unnamed cableway station", "elevation": None}

    border = swiss_border()

    def in_switzerland(station):
        return border.contains(shapely.Point(station["lon"], station["lat"]))

    pairs = []
    for line in lines:
        if len(line) < 2:
            continue
        first, second = end_station(line[0]), end_station(line[-1])
        if (first["lat"], first["lon"]) == (second["lat"], second["lon"]):
            continue
        # Skip lines fully abroad before the slow height lookup.
        if not in_switzerland(first) and not in_switzerland(second):
            continue
        pairs.append((first, second, line))

    end_points = list({(s["lat"], s["lon"]) for pair in pairs for s in pair[:2]})
    heights = lookup_heights(end_points)

    def elevation(station):
        height = heights.get(height_key(station["lat"], station["lon"]))
        return height if height is not None else station["elevation"]

    tops = {}
    for first, second, line in pairs:
        first_elevation, second_elevation = elevation(first), elevation(second)
        if first_elevation is None or second_elevation is None:
            continue
        if first_elevation < second_elevation:
            top, top_elevation, bottom_elevation = second, second_elevation, first_elevation
        else:
            top, top_elevation, bottom_elevation = first, first_elevation, second_elevation

        if not in_switzerland(top):
            continue

        entry = tops.setdefault(
            (top["lat"], top["lon"]),
            {**top, "elevation": top_elevation, "bottom_elevation": bottom_elevation, "lines": []},
        )
        entry["bottom_elevation"] = min(entry["bottom_elevation"], bottom_elevation)
        entry["lines"].append(line)

    return merge_duplicate_stations(list(tops.values()))



def snow_band_at(snow_timepoint, lat, lon):
    """Return (lower, upper) cm of the MeteoSwiss snow band at a point, or None below 5 cm."""
    x, y = WGS84_TO_LV03.transform(lon, lat)
    point = shapely.Point(x, y)
    for index in range(len(SNOW_BANDS) - 1, -1, -1):
        tree = snow_area_index(snow_timepoint, SNOW_BANDS[index])
        if tree is not None and len(tree.query(point, predicate="intersects")):
            upper = SNOW_BANDS[index + 1] if index + 1 < len(SNOW_BANDS) else None
            return SNOW_BANDS[index], upper
    return None


@st.cache_data(ttl=7 * 24 * 3600, show_spinner=False)
def winter_accommodations_near(lat, lon, radius_km):
    """swisstopo winter accommodations within radius_km (straight line), nearest first.

    Returns (accommodations, truncated). The identify service returns at most 200 features.
    """
    easting, northing = WGS84_TO_LV95.transform(lon, lat)
    radius_m = radius_km * 1000
    response = requests.get(
        IDENTIFY_URL,
        params={
            "geometryType": "esriGeometryEnvelope",
            "geometry": f"{easting - radius_m},{northing - radius_m},{easting + radius_m},{northing + radius_m}",
            "layers": "all:ch.swisstopo.unterkuenfte-winter",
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
            hut_lon, hut_lat = COORDINATE_TRANSFORMER.transform(x, y)
            accommodations.append({
                "name": feature["properties"].get("name") or "Unnamed",
                "lat": hut_lat,
                "lon": hut_lon,
                "distance_m": distance_m,
            })

    accommodations.sort(key=lambda item: item["distance_m"])
    return accommodations, len(results) >= 200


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
                "layers": "all:ch.swisstopo.unterkuenfte-winter",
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
            lon, lat = COORDINATE_TRANSFORMER.transform(x, y)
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


def nearest_slf_station(lat, lon):
    """Nearest SLF/IMIS station with a snow-height value today, or None."""
    stations, daily_snow = fetch_slf_snow()
    snow_by_station = {item["station_code"]: item for item in daily_snow if item.get("station_code")}
    best = None
    for station in stations:
        measurement = snow_by_station.get(station.get("code"))
        if station.get("lat") is None or station.get("lon") is None or not measurement:
            continue
        if not isinstance(measurement.get("HS"), (int, float)):
            continue
        km = approximate_km({"lat": lat, "lon": lon}, station)
        if best is None or km < best[0]:
            best = (km, station, measurement)
    return best


@st.cache_data(show_spinner="Loading SLF avalanche bulletin…")
def fetch_avalanche_bulletin():
    """Current SLF avalanche bulletin (CAAML as GeoJSON). Refreshed only by the manual refresh button."""
    response = requests.get(AVALANCHE_BULLETIN_URL, headers=HTTP_HEADERS, timeout=60)
    response.raise_for_status()
    return response.json()


def bulletin_validity(bulletin):
    """(publication time, valid until) as aware datetimes, from the first rated feature."""
    for feature in bulletin.get("features", []):
        properties = feature.get("properties", {})
        if properties.get("validTime"):
            parse = lambda text: datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
            return parse(properties["publicationTime"]), parse(properties["validTime"]["endTime"])
    return None, None


@st.cache_resource(show_spinner=False)
def avalanche_region_index(publication_key):
    """Warning regions with their danger level, as (STRtree in WGS84, list of region dicts).

    `publication_key` is only a cache key so a new bulletin builds a new index.
    """
    bulletin = fetch_avalanche_bulletin()
    regions = []
    for feature in bulletin.get("features", []):
        properties = feature.get("properties", {})
        try:
            geometry = shapely.make_valid(shapely.geometry.shape(feature["geometry"]))
        except (KeyError, ValueError, TypeError):
            continue
        ratings = properties.get("dangerRatings") or []
        levels = [DANGER_LEVELS.get(rating.get("mainValue"), 0) for rating in ratings]
        level = max(levels) if levels else 0
        subdivision = None
        for rating in ratings:
            if DANGER_LEVELS.get(rating.get("mainValue"), 0) == level:
                subdivision = rating.get("customData", {}).get("CH", {}).get("subdivision")
        problems = []
        for problem in properties.get("avalancheProblems") or []:
            text = problem.get("customData", {}).get("CH", {}).get("coreZoneText")
            label = problem.get("problemType", "").replace("_", " ")
            entry = f"{label}: {text}" if text else label
            if entry and entry not in problems:
                problems.append(entry)
        regions.append({
            "geometry": geometry,
            "names": ", ".join(region.get("name", "") for region in properties.get("regions", [])),
            "level": level,
            "subdivision": subdivision,
            "problems": problems,
            "fill": properties.get("fill") if properties.get("fill") not in (None, "null") else None,
        })
    return STRtree([region["geometry"] for region in regions]), regions


@st.cache_resource(show_spinner=False)
def avalanche_overlay_geojson(publication_key):
    """Simplified warning-region polygons for display only."""
    _, regions = avalanche_region_index(publication_key)
    features = []
    for region in regions:
        features.append({
            "type": "Feature",
            "geometry": shapely.geometry.mapping(region["geometry"].simplify(0.002)),
            "properties": {
                "names": region["names"],
                "danger": danger_label(region["level"], region["subdivision"]),
                "fill": region["fill"],
            },
        })
    return {"type": "FeatureCollection", "features": features}


def danger_label(level, subdivision=None):
    if level == 0:
        return "not rated"
    suffix = {"plus": "+", "minus": "−"}.get(subdivision, "")
    return f"{level}{suffix} {DANGER_NAMES[level]}"


def avalanche_levels_at(publication_key, lats, lons):
    """Highest danger level (0 = not rated) of the warning region at each point, plus region indices."""
    tree, regions = avalanche_region_index(publication_key)
    points = shapely.points(np.asarray(lons), np.asarray(lats))
    levels = np.zeros(len(points), dtype=int)
    region_of = np.full(len(points), -1)
    hit_points, hit_regions = tree.query(points, predicate="intersects")
    for point_index, region_index in zip(hit_points, hit_regions):
        if regions[region_index]["level"] >= levels[point_index]:
            levels[point_index] = regions[region_index]["level"]
            region_of[point_index] = region_index
    return levels, region_of


def lv95_to_lv03(xs, ys):
    """LV95 → LV03 by the official false-origin shift (accurate to about 1 m)."""
    return np.asarray(xs) - 2_000_000, np.asarray(ys) - 1_000_000


def fetch_wildlife_zones(easting, northing, radius_m):
    """Wildlife rest zones (FOEN/cantons) intersecting the box, as LV95 shapely geometries."""
    response = requests.get(
        IDENTIFY_URL,
        params={
            "geometryType": "esriGeometryEnvelope",
            "geometry": f"{easting - radius_m},{northing - radius_m},{easting + radius_m},{northing + radius_m}",
            "layers": "all:ch.bafu.wrz-wildruhezonen_portal",
            "sr": 2056,
            "returnGeometry": "true",
            "geometryFormat": "geojson",
            "tolerance": 0,
            "limit": 200,
        },
        headers=HTTP_HEADERS,
        timeout=60,
    )
    response.raise_for_status()
    results = response.json().get("results", [])
    zones = []
    for feature in results:
        try:
            geometry = shapely.make_valid(shapely.geometry.shape(feature["geometry"]))
        except (KeyError, ValueError, TypeError):
            continue
        properties = feature.get("properties", {})
        zones.append({
            "geometry": geometry,
            "name": properties.get("wrz_name") or properties.get("label") or "Wildlife rest zone",
            "status": properties.get("schutzs_de"),
            "period": properties.get("schutzzeit"),
        })
    return zones, len(results) >= 200


def fetch_steep_mask(easting, northing, radius_m):
    """Boolean raster of slope ≥ 30° (swisstopo WMS) for the box, plus its pixel size in metres.

    Any non-transparent pixel of `ch.swisstopo.hangneigung-ueber_30` counts as steep.
    """
    pixel_m = max(10.0, 2 * radius_m / 2000)
    size = int(round(2 * radius_m / pixel_m))
    response = requests.get(
        "https://wms.geo.admin.ch/",
        params={
            "SERVICE": "WMS",
            "VERSION": "1.3.0",
            "REQUEST": "GetMap",
            "LAYERS": "ch.swisstopo.hangneigung-ueber_30",
            "STYLES": "",
            "CRS": "EPSG:2056",
            "BBOX": f"{easting - radius_m},{northing - radius_m},{easting + radius_m},{northing + radius_m}",
            "WIDTH": size,
            "HEIGHT": size,
            "FORMAT": "image/png",
            "TRANSPARENT": "true",
        },
        headers=HTTP_HEADERS,
        timeout=120,
    )
    response.raise_for_status()
    if not response.headers.get("content-type", "").startswith("image/png"):
        raise ValueError(f"Slope WMS returned {response.headers.get('content-type')}: {response.text[:200]}")
    image = np.array(Image.open(io.BytesIO(response.content)).convert("RGBA"))
    return image[..., 3] > 0, 2 * radius_m / size


def box_counts(mask, half_window):
    """Number of True pixels in a (2k+1)² window around every pixel, via an integral image."""
    padded = np.pad(mask.astype(np.int32), half_window + 1)
    integral = padded.cumsum(0).cumsum(1)
    k = half_window
    size = 2 * k + 1
    return (
        integral[size:, size:]
        - integral[:-size, size:]
        - integral[size:, :-size]
        + integral[:-size, :-size]
    )[: mask.shape[0], : mask.shape[1]]


def station_grid(station_lat, station_lon, radius_km):
    """Candidate grid (250 m spacing) within radius_km of a station.

    Returns LV95 xs/ys, straight-line distance (m) and WGS84 lats/lons. Deterministic, so
    flags saved for a station and radius line up with a regenerated grid.
    """
    easting, northing = WGS84_TO_LV95.transform(station_lon, station_lat)
    radius_m = radius_km * 1000
    offsets = np.arange(-radius_m, radius_m + 1, CANDIDATE_SPACING_M)
    grid_x, grid_y = np.meshgrid(easting + offsets, northing + offsets)
    xs, ys = grid_x.ravel(), grid_y.ravel()
    distance = np.hypot(xs - easting, ys - northing)
    inside = distance <= radius_m
    xs, ys, distance = xs[inside], ys[inside], distance[inside]
    lons, lats = COORDINATE_TRANSFORMER.transform(xs, ys)
    return {
        "easting": easting,
        "northing": northing,
        "radius_m": radius_m,
        "xs": xs,
        "ys": ys,
        "distance": distance,
        "lats": np.asarray(lats),
        "lons": np.asarray(lons),
    }


def static_filter_path(station_lat, station_lon, radius_km):
    return GRID_CACHE_DIR / f"{station_lat:.5f}_{station_lon:.5f}_{radius_km}km.npz"


def static_filters(station_lat, station_lon, radius_km):
    """Wildlife-zone and slope flags for a station's grid. Downloaded once, then read from disk.

    Both sources are static, so the file never expires. Safe to call from worker threads.
    """
    path = static_filter_path(station_lat, station_lon, radius_km)
    if path.exists():
        try:
            with np.load(path) as saved:
                return {key: saved[key] for key in saved.files}
        except (OSError, ValueError):
            pass

    grid = station_grid(station_lat, station_lon, radius_km)
    easting, northing, radius_m = grid["easting"], grid["northing"], grid["radius_m"]
    xs, ys = grid["xs"], grid["ys"]

    zones, zones_truncated = fetch_wildlife_zones(easting, northing, radius_m)
    in_zone = np.zeros(len(xs), dtype=bool)
    if zones:
        zone_tree = STRtree([zone["geometry"] for zone in zones])
        hit_points, _ = zone_tree.query(shapely.points(xs, ys), predicate="intersects")
        in_zone[np.unique(hit_points)] = True

    steep, pixel_m = fetch_steep_mask(easting, northing, radius_m)
    columns = np.clip(((xs - (easting - radius_m)) / pixel_m).astype(int), 0, steep.shape[1] - 1)
    rows = np.clip((((northing + radius_m) - ys) / pixel_m).astype(int), 0, steep.shape[0] - 1)
    near_k = max(1, int(round(STEEP_EXCLUSION_M / pixel_m)))
    wide_k = max(1, int(round(STEEP_CONTEXT_M / pixel_m)))
    steep_near = box_counts(steep, near_k)[rows, columns] > 0
    steep_share = (box_counts(steep, wide_k)[rows, columns] / (2 * wide_k + 1) ** 2).astype(np.float32)

    result = {
        "in_zone": in_zone,
        "steep_near": steep_near,
        "steep_share": steep_share,
        "zones_truncated": np.array(zones_truncated),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.stem + ".partial.npz")
    np.savez_compressed(temporary, **result)
    temporary.replace(path)
    return result


def prepare_static_filters(stations, radius_km):
    """Download slope and wildlife data for stations not on disk yet, with a progress bar.

    Returns the number of stations that failed.
    """
    missing = [
        station for station in stations
        if not static_filter_path(station["lat"], station["lon"], radius_km).exists()
    ]
    if not missing:
        return 0

    progress = st.progress(0.0, text=f"Downloading slope and wildlife data for {len(missing)} stations (one time)…")
    failed = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [
            pool.submit(static_filters, station["lat"], station["lon"], radius_km)
            for station in missing
        ]
        for done, future in enumerate(as_completed(futures), start=1):
            try:
                future.result()
            except (requests.RequestException, ValueError, KeyError, OSError):
                failed += 1
            progress.progress(done / len(missing), text=f"Slope and wildlife data: {done}/{len(missing)} stations")
    progress.empty()
    return failed


def evaluate_grid(station_lat, station_lon, radius_km, minimum_snow, snow_timepoint, max_danger, bulletin_key):
    """Apply all filters to a station's grid and score what is left.

    Returns (candidates sorted by score, funnel counts, notes). Distances are straight line.
    `bulletin_key` is None when no bulletin is loaded; the avalanche filter is then skipped.
    """
    grid = station_grid(station_lat, station_lon, radius_km)
    static = static_filters(station_lat, station_lon, radius_km)
    xs, ys, distance = grid["xs"], grid["ys"], grid["distance"]
    lats, lons, radius_m = grid["lats"], grid["lons"], grid["radius_m"]
    notes = []
    funnel = [("Grid points (250 m spacing)", len(xs))]

    # 0. Inside Switzerland: snow model, wildlife zones and the SLF bulletin only cover Switzerland.
    in_switzerland = shapely.contains_xy(swiss_border(), lons, lats)
    if not in_switzerland.all():
        funnel.append(("Inside Switzerland", int(in_switzerland.sum())))

    # The saved static filters run first, so the slower snow and avalanche lookups
    # only touch points that are still in the running.
    keep = in_switzerland.copy()

    # 1. Outside wildlife rest zones.
    if bool(static["zones_truncated"]):
        notes.append("Wildlife zone service hit its 200-result limit; some zones may be missing.")
    keep &= ~static["in_zone"]
    funnel.append(("Outside wildlife rest zones", int(keep.sum())))

    # 2. No slope ≥ 30° within 50 m; steep share within 150 m feeds the score.
    steep_share = static["steep_share"]
    keep &= ~static["steep_near"]
    funnel.append(("No slope ≥ 30° within 50 m", int(keep.sum())))

    # 3. Snow band per point (MeteoSwiss model, LV03), deepest band first, down to the minimum.
    min_index = SNOW_BANDS.index(minimum_snow)
    band = np.full(len(xs), -1)
    lv03_x, lv03_y = lv95_to_lv03(xs, ys)
    for index in range(len(SNOW_BANDS) - 1, min_index - 1, -1):
        todo = np.flatnonzero(keep & (band < 0))
        if len(todo) == 0:
            break
        tree = snow_area_index(snow_timepoint, SNOW_BANDS[index])
        if tree is None:
            continue
        band[todo[points_in_tree(tree, lv03_x[todo], lv03_y[todo])]] = index
    keep &= band >= min_index
    funnel.append((f"With ≥ {minimum_snow} cm snow (model)", int(keep.sum())))

    # 4. Avalanche danger of the warning region (highest level in the region, all elevations/aspects).
    danger = np.zeros(len(xs), dtype=int)
    danger_region = np.full(len(xs), -1)
    region_list = []
    if bulletin_key is None:
        notes.append("No avalanche bulletin loaded; avalanche danger was not checked.")
    else:
        todo = np.flatnonzero(keep)
        if len(todo):
            danger[todo], danger_region[todo] = avalanche_levels_at(bulletin_key, lats[todo], lons[todo])
        region_list = avalanche_region_index(bulletin_key)[1]
        # Points with no warning region at all are outside SLF coverage and are removed.
        keep &= (danger <= max_danger) & (danger_region >= 0)
        funnel.append((f"Avalanche danger ≤ {max_danger} {DANGER_NAMES[max_danger]} (region)", int(keep.sum())))
        if keep.any() and (danger[keep] == 0).any():
            notes.append("Some candidates are in regions without a danger rating (not rated by SLF today).")

    # Score: 40 % closeness to the station, 30 % snow above the minimum, 30 % gentle surroundings.
    snow_bonus = np.clip((band - min_index) / 2, 0, 1)
    score = 100 * (
        0.4 * (1 - distance / radius_m)
        + 0.3 * snow_bonus
        + 0.3 * (1 - steep_share)
    )

    candidates = []
    for index in np.flatnonzero(keep):
        b = band[index]
        upper = SNOW_BANDS[b + 1] if b + 1 < len(SNOW_BANDS) else None
        region_index = danger_region[index]
        subdivision = region_list[region_index]["subdivision"] if region_index >= 0 else None
        candidates.append({
            "danger": danger_label(int(danger[index]), subdivision) if bulletin_key else "not checked",
            "lat": float(lats[index]),
            "lon": float(lons[index]),
            "distance_m": float(distance[index]),
            "snow_band": f"{SNOW_BANDS[b]}–{upper} cm" if upper else f"≥ {SNOW_BANDS[b]} cm",
            "steep_share": float(steep_share[index]),
            "score": float(score[index]),
        })
    candidates.sort(key=lambda item: -item["score"])
    return candidates, funnel, notes


@st.cache_data(ttl=24 * 3600, show_spinner="Finding igloo spot candidates…")
def generate_candidates(
    station_lat, station_lon, radius_km, minimum_snow, snow_timepoint, max_danger, bulletin_key
):
    return evaluate_grid(
        station_lat, station_lon, radius_km, minimum_snow, snow_timepoint, max_danger, bulletin_key
    )


@st.cache_data(ttl=24 * 3600, show_spinner="Placing igloo spots…")
def best_spots(station_keys, radius_km, minimum_snow, snow_timepoint, max_danger, bulletin_key):
    """Best-scoring candidate per station, as {station_key: candidate}. Stations without one are left out.

    Expects `prepare_static_filters` to have run, so nothing is downloaded here.
    """
    spots = {}
    for lat, lon in station_keys:
        if not static_filter_path(lat, lon, radius_km).exists():
            continue
        candidates, _, _ = evaluate_grid(lat, lon, radius_km, minimum_snow, snow_timepoint, max_danger, bulletin_key)
        if candidates:
            spots[(lat, lon)] = candidates[0]
    return spots


def map_geo_admin_link(lat, lon):
    easting, northing = WGS84_TO_LV95.transform(lon, lat)
    return (
        f"https://map.geo.admin.ch/#/map?lang=de&center={easting:.0f},{northing:.0f}"
        f"&z=8&bgLayer=ch.swisstopo.pixelkarte-farbe&crosshair=marker"
    )


def render_station_details(
    station, is_match, snow_timepoint, minimum_snow, radius_km, bulletin_key, accommodation_key
):
    st.subheader(station["name"])
    if not is_match:
        st.warning(f"Does not meet the current filter (≥ {minimum_snow} cm within {radius_km} km).")

    top, bottom = station["elevation"], station["bottom_elevation"]
    col_top, col_bottom = st.columns(2)
    col_top.metric("Top station", f"{top:.0f} m")
    col_bottom.metric("Bottom station", f"{bottom:.0f} m", f"+{top - bottom:.0f} m", delta_color="off")
    st.caption("Elevations: swisstopo terrain height at the mapped station point.")

    st.markdown(f"**Accommodation at the top station** (≤ {TOP_ACCOMMODATION_M} m, straight line)")
    if accommodation_key is None:
        st.write("Accommodation data not loaded.")
    else:
        beds = accommodations_at(accommodation_key, station["lat"], station["lon"])
        if beds:
            for item in beds:
                name = f"[{item['name']}]({item['website']})" if item.get("website") else item["name"]
                st.write(f"- 🛏 {name}, {item['kind'].lower()}, {item['distance_m']:.0f} m · {item['source']}")
        else:
            st.write("None found.")
        st.caption("From swisstopo winter accommodations and OpenStreetMap. Winter opening and free beds are not known; check before you go.")

    st.markdown("**Snow (MeteoSwiss model estimate, 1 km)**")
    if snow_timepoint is None:
        st.write("Snow map unavailable.")
    else:
        band = snow_band_at(snow_timepoint, station["lat"], station["lon"])
        if band is None:
            st.write("At the station: under 5 cm")
        else:
            lower, upper = band
            st.write(f"At the station: {lower}–{upper} cm" if upper else f"At the station: ≥ {lower} cm")
        if "snow_distance_m" in station:
            distance_m = station["snow_distance_m"]
            st.write(
                f"Nearest area with ≥ {minimum_snow} cm: "
                + ("at the station" if distance_m == 0 else f"{distance_m / 1000:.1f} km (straight line)")
            )

    st.markdown("**Avalanche bulletin (SLF)**")
    if bulletin_key is None:
        st.write("Bulletin not loaded.")
    else:
        levels, region_of = avalanche_levels_at(bulletin_key, [station["lat"]], [station["lon"]])
        regions = avalanche_region_index(bulletin_key)[1]
        if region_of[0] < 0:
            st.write("No warning region at this point.")
        else:
            region = regions[region_of[0]]
            st.write(f"{region['names']}: **{danger_label(region['level'], region['subdivision'])}**")
            for problem in region["problems"]:
                st.caption(f"• {problem}")
        st.link_button(
            "Full bulletin on slf.ch",
            "https://www.slf.ch/en/avalanche-bulletin-and-snow-situation/",
        )

    st.markdown("**Nearest measured snow (SLF/IMIS station)**")
    try:
        nearest = nearest_slf_station(station["lat"], station["lon"])
    except (requests.RequestException, ValueError) as error:
        nearest = None
        st.write(f"Could not load SLF stations: {error}")
    if nearest:
        km, slf_station, measurement = nearest
        new_snow = measurement.get("HN_1D")
        slf_elevation = slf_station.get("elevation")
        slf_elevation_text = f"{slf_elevation:.0f} m" if isinstance(slf_elevation, (int, float)) else "? m"
        st.write(
            f"{slf_station.get('label', slf_station.get('code'))}, {slf_elevation_text}, "
            f"{km:.1f} km away: **{measurement['HS']:.0f} cm**"
            + (f", new snow 1 day {new_snow:.0f} cm" if isinstance(new_snow, (int, float)) else "")
        )
        measured = str(measurement.get("measure_date", "?"))[:10]
        st.caption(f"Measured {measured}. A point value, not the snow at this station.")

    st.markdown(f"**Winter accommodations within {radius_km} km** (straight line)")
    try:
        accommodations, truncated = winter_accommodations_near(station["lat"], station["lon"], radius_km)
    except (requests.RequestException, ValueError, KeyError) as error:
        accommodations, truncated = [], False
        st.write(f"Could not load accommodations: {error}")
    if accommodations:
        heights = lookup_heights([(item["lat"], item["lon"]) for item in accommodations])
        for item in accommodations[:10]:
            height = heights.get(height_key(item["lat"], item["lon"]))
            height_text = f", {height:.0f} m" if height is not None else ""
            st.write(f"- {item['name']}{height_text}, {item['distance_m'] / 1000:.1f} km")
        if len(accommodations) > 10:
            st.caption(f"…and {len(accommodations) - 10} more.")
        if truncated:
            st.caption("The swisstopo service returned its 200-result maximum; the list may be incomplete.")
    else:
        st.write("None in this radius.")

    st.link_button("Open in map.geo.admin.ch", map_geo_admin_link(station["lat"], station["lon"]))


def render_candidates(station, candidate_result):
    st.divider()
    st.markdown("**Igloo spot candidates**")
    if candidate_result is None:
        st.write("Not available (snow map or a filter source could not be loaded).")
        return

    candidates, funnel, notes = candidate_result
    for label, count in funnel:
        st.caption(f"{label}: **{count}**")
    for note in notes:
        st.warning(note)

    if not candidates:
        st.info(
            "No grid point passes all filters. The list above shows which filter removed them; "
            "try a larger radius, a lower snow depth or, with care, a higher danger level."
        )
        return

    top = candidates[:TOP_CANDIDATES]
    heights = lookup_heights([(item["lat"], item["lon"]) for item in top])
    rows = []
    for rank, item in enumerate(top, start=1):
        height = heights.get(height_key(item["lat"], item["lon"]))
        rows.append({
            "#": rank,
            "Score": round(item["score"]),
            "Dist. km": round(item["distance_m"] / 1000, 1),
            "Elev. m": round(height) if height is not None else None,
            "Δ to top m": round(height - station["elevation"]) if height is not None else None,
            "Snow": item["snow_band"],
            "Avalanche": item["danger"],
            "Steep ≤150 m": f"{item['steep_share']:.0%}",
        })
    st.dataframe(rows, hide_index=True, use_container_width=True)
    st.caption(
        "Score: 40 % closeness to the station, 30 % snow above your minimum, "
        "30 % little steep terrain within 150 m. Distances are straight line, not walking. "
        "Snow is a model estimate. Avalanche danger is the region's highest level; slopes above "
        "a spot are not checked. Glaciers and frozen lakes are not checked yet."
    )

    choice = st.selectbox(
        "Open a candidate in map.geo.admin.ch",
        options=range(len(top)),
        format_func=lambda index: f"#{index + 1} · {top[index]['distance_m'] / 1000:.1f} km · {top[index]['snow_band']}",
    )
    st.link_button("Open candidate", map_geo_admin_link(top[choice]["lat"], top[choice]["lon"]))


st.title("IgluDashboard")

SNOW_DEPTH_OPTIONS = [5, 20, 50, 80, 120, 200, 300, 400]

with st.sidebar:
    st.header("Snow depth")
    minimum_snow = st.select_slider(
        "Minimum snow depth",
        options=SNOW_DEPTH_OPTIONS,
        value=80,
        format_func=lambda value: f"{value} cm",
    )

    st.caption("Green areas meet or exceed this snow depth.")

    with st.expander("Additional map overlays", expanded=False):
        show_snow_depth = st.toggle("MeteoSwiss stations", value=False)
        show_slf_snow = st.toggle("SLF/IMIS stations", value=False)
        show_slf_surface = st.toggle("Estimated station surface", value=False)
        show_winter_huts = st.toggle("Winter accommodations", value=False)
        show_slope = st.toggle("Slope over 30°", value=False)
        show_wildlife = st.toggle("Wildlife rest zones", value=False)
        show_avalanche = st.toggle("Avalanche bulletin regions", value=False)
        dark_basemap = st.toggle(
            "Dark base map",
            value=True,
            help="Darkens only the swisstopo base map; snow, slope and other overlays keep their colours.",
        )

    show_meteo_snow = True

    st.divider()
    st.header("Avalanche danger")
    max_danger = st.select_slider(
        "Highest acceptable danger level",
        options=[1, 2, 3, 4],
        value=2,
        format_func=lambda level: f"{level} {DANGER_NAMES[level]}",
        help="Candidates in SLF warning regions above this level are removed. "
        "The region's highest level is used, for all elevations and aspects.",
    )

    bulletin_key = None
    try:
        bulletin = fetch_avalanche_bulletin()
        published, valid_until = bulletin_validity(bulletin)
        if published:
            bulletin_key = published.isoformat()
            local = lambda moment: moment.astimezone().strftime("%d.%m. %H:%M")
            st.caption(f"SLF bulletin published {local(published)}, valid until {local(valid_until)}.")
            if valid_until < datetime.datetime.now(datetime.timezone.utc):
                st.warning("This bulletin has expired. Press refresh to load the current one.")
    except (requests.RequestException, ValueError, KeyError) as error:
        st.error(f"Could not load the avalanche bulletin: {error}")

    if st.button("Refresh snow & avalanche data"):
        fetch_meteo_snow_map.clear()
        fetch_snow_depth.clear()
        fetch_slf_snow.clear()
        fetch_avalanche_bulletin.clear()
        st.rerun()

    st.divider()
    st.header("Cableways")
    show_cableways = st.toggle(
        "Show cableways",
        value=True,
        help="Shows only cableways whose top station has an area with the selected snow depth within the radius (OpenStreetMap data).",
    )

    radius_km = st.slider(
        "Radius from top station",
        min_value=1,
        max_value=30,
        value=8,
        step=1,
        format="%d km",
        help="Straight-line search radius around identified cableway top stations.",
    )
    require_accommodation = st.toggle(
        "Only with accommodation at the top station",
        value=False,
        help=f"Keeps igloos whose top station has a hotel, hut or other place to stay within "
        f"{TOP_ACCOMMODATION_M} m (straight line; swisstopo winter accommodations and OpenStreetMap). "
        "Opening times in winter are not known.",
    )

map_column, detail_column = st.columns([3, 1.2], gap="medium")
snow_timepoint = None
top_stations = []
matches = []
match_by_key = {}
spots = {}
accommodation_key = None
top_accommodation = {}
selected_key = None
selected = None
candidate_result = None

with map_column:
    show_official_slf_snow = False

    if show_official_slf_snow:
        st.subheader("Official SLF/OSHD snow depth")
        st.info("The official map opens in a browser tab because White Risk does not allow embedded login pages.")
        st.link_button(
            "Open official SLF snow-depth map",
            "https://whiterisk.ch/en/snow/depth",
            use_container_width=True,
        )
        st.markdown("[Read the OSHD model information](https://www.slf.ch/en/avalanche-bulletin-and-snow-situation/snow-maps/information-about-snow-depth/)")

    else:
        m = folium.Map(
            location=[46.8182, 8.2275],
            zoom_start=8,
            min_zoom=7,
            max_zoom=18,
            control_scale=True,
            prefer_canvas=True,
        )

        folium.TileLayer(
            tiles=SWISSTOPO_TILE_URL,
            name="swisstopo Swiss Map",
            attr="© swisstopo",
            max_native_zoom=18,
            overlay=False,
            className="swisstopo-basemap",
        ).add_to(m)
        if dark_basemap:
            m.get_root().header.add_child(folium.Element(
                "<style>"
                ".swisstopo-basemap{filter:invert(1) hue-rotate(180deg) brightness(.85) contrast(.9) saturate(.6);}"
                ".leaflet-container{background:#0E1117;}"
                "</style>"
            ))

        if show_avalanche and bulletin_key is not None:
            folium.GeoJson(
                avalanche_overlay_geojson(bulletin_key),
                name="Avalanche danger (SLF)",
                style_function=lambda feature: {
                    "fillColor": feature["properties"]["fill"] or "#9CA3AF",
                    "color": "#111827",
                    "weight": 0.5,
                    "fillOpacity": 0.35 if feature["properties"]["fill"] else 0.1,
                },
                tooltip=folium.GeoJsonTooltip(fields=["names", "danger"], aliases=["Region", "Danger"]),
                interactive=True,
            ).add_to(m)

        wms_overlays = (
            (show_winter_huts, "ch.swisstopo.unterkuenfte-winter", "Winter accommodations — swisstopo"),
            (show_slope, "ch.swisstopo.hangneigung-ueber_30", "Slope over 30° — swisstopo"),
            (show_wildlife, "ch.bafu.wrz-wildruhezonen_portal", "Wildlife rest zones — FOEN/cantons"),
        )

        for enabled, layer_id, name in wms_overlays:
            if enabled:
                folium.raster_layers.WmsTileLayer(
                    url="https://wms.geo.admin.ch",
                    name=name,
                    layers=layer_id,
                    fmt="image/png",
                    transparent=True,
                    attr="© swisstopo / federal and cantonal authorities",
                    overlay=True,
                    control=True,
                ).add_to(m)

        if show_snow_depth:
            try:
                snow_data = fetch_snow_depth()
                snow_layer = folium.FeatureGroup(name="Snow depth stations (MeteoSwiss)", show=True)

                for feature in snow_data.get("features", []):
                    coordinates = feature.get("geometry", {}).get("coordinates")
                    if not coordinates:
                        continue

                    lon, lat = COORDINATE_TRANSFORMER.transform(coordinates[0], coordinates[1])
                    properties = feature.get("properties", {})
                    station_name = properties.get("station_name", "Unknown station")
                    station_id = feature.get("id", "")
                    value = properties.get("value", "N/A")
                    unit = properties.get("unit", "cm")
                    altitude = properties.get("altitude", "N/A")
                    reference_ts = properties.get("reference_ts", "N/A")

                    popup = folium.Popup(
                        f"<b>{station_name} ({station_id})</b><br>"
                        f"Snow depth: {value} {unit}<br>"
                        f"Altitude: {altitude} m<br>"
                        f"Measured: {reference_ts}",
                        max_width=260,
                    )
                    folium.CircleMarker(
                        location=[lat, lon],
                        radius=5,
                        color="#0B7285",
                        fill=True,
                        fill_color="#66D9EF",
                        fill_opacity=0.9,
                        popup=popup,
                    ).add_to(snow_layer)

                snow_layer.add_to(m)
            except (requests.RequestException, ValueError) as error:
                st.error(f"Could not refresh snow-depth data: {error}")

        if show_slf_snow:
            try:
                stations, daily_snow = fetch_slf_snow()
                snow_by_station = {
                    item["station_code"]: item
                    for item in daily_snow
                    if item.get("station_code")
                }
                slf_layer = folium.FeatureGroup(name="SLF/IMIS snow stations", show=True)

                for station in stations:
                    station_code = station.get("code")
                    measurement = snow_by_station.get(station_code)
                    if not station.get("lat") or not station.get("lon"):
                        continue

                    snow_height = measurement.get("HS") if measurement else "N/A"
                    new_snow = measurement.get("HN_1D") if measurement else "N/A"
                    measured_at = measurement.get("measure_date") if measurement else "N/A"
                    popup = folium.Popup(
                        f"<b>{station.get('label', station_code)} ({station_code})</b><br>"
                        f"Source: SLF IMIS<br>"
                        f"Snow height: {snow_height} cm<br>"
                        f"New snow (1 day): {new_snow} cm<br>"
                        f"Altitude: {station.get('elevation', 'N/A')} m<br>"
                        f"Measured/model date: {measured_at}",
                        max_width=280,
                    )
                    folium.CircleMarker(
                        location=[station["lat"], station["lon"]],
                        radius=6,
                        color="#7048E8",
                        fill=True,
                        fill_color="#9775FA",
                        fill_opacity=0.9,
                        popup=popup,
                    ).add_to(slf_layer)

                slf_layer.add_to(m)
            except (requests.RequestException, ValueError) as error:
                st.error(f"Could not refresh SLF snow data: {error}")

        try:
            if show_slf_surface:
                stations, daily_snow = fetch_slf_snow()
                snow_by_station = {
                    item["station_code"]: item
                    for item in daily_snow
                    if item.get("station_code")
                }

                heat_data = []
                for station in stations:
                    measurement = snow_by_station.get(station.get("code"))
                    snow_height = measurement.get("HS") if measurement else None

                    if (
                        station.get("lat") is not None
                        and station.get("lon") is not None
                        and isinstance(snow_height, (int, float))
                        and snow_height >= 0
                    ):
                        heat_data.append([station["lat"], station["lon"], float(snow_height)])

                if heat_data:
                    HeatMap(
                        data=heat_data,
                        name="Estimated snow-depth surface (SLF points)",
                        min_opacity=0.25,
                        max_val=max(val[2] for val in heat_data),
                        radius=35,
                        blur=25,
                        gradient={
                            0.1: "#D0EBFF",
                            0.3: "#74C0FC",
                            0.5: "#4DABF7",
                            0.7: "#9775FA",
                            1.0: "#7048E8",
                        },
                        overlay=True,
                        control=True,
                    ).add_to(m)
        except Exception as e:
            st.error(f"Could not add snow depth HeatMap: {e}")

        if show_meteo_snow:
            try:
                image_data, animation_data = fetch_meteo_snow_map()
                snow_geojson = meteoswiss_snow_geojson(image_data)
                snow_geojson["features"] = [
                    feature
                    for feature in snow_geojson["features"]
                    if feature["properties"]["minimum"] >= minimum_snow
                ]

                folium.GeoJson(
                    snow_geojson,
                    name=f"Areas with at least {minimum_snow} cm snow",
                    style_function=lambda feature: {
                        "fillColor": "#22C55E",
                        "color": "#16A34A",
                        "weight": 0,
                        "fillOpacity": 0.58,
                    },
                    overlay=True,
                ).add_to(m)

                picture = animation_data["map_images"][0]["pictures"][0]
                # Cache key for everything derived from this snow map. The image URL holds the
                # MeteoSwiss version and the date and time, so a newer map always gets a new key
                # (the time of day alone repeats every day).
                snow_timepoint = picture["url"]
                st.caption(
                    f"MeteoSwiss snow height — {picture.get('day', '?')} {picture['timepoint']} "
                    f"(modeled, 1 x 1 km)"
                )
            except (requests.RequestException, ValueError, KeyError) as error:
                st.error(f"Could not load MeteoSwiss snow-height model: {error}")

        if show_cableways:
            try:
                stations, lines, cableways_fetched_at = fetch_cableway_network()
                cableway_age_days = (time.time() - cableways_fetched_at) / 86400
                if cableway_age_days > CABLEWAY_CACHE_MAX_AGE / 86400:
                    st.warning(
                        f"Overpass unavailable — showing saved cableway data "
                        f"from {cableway_age_days:.0f} days ago."
                    )
                top_stations = find_top_stations(cableways_fetched_at)

                if snow_timepoint is None:
                    st.info("Snow map unavailable, so no cableways can be checked against it.")
                    matches = []
                else:
                    matches = relevant_top_stations(top_stations, snow_timepoint, minimum_snow, radius_km)

                if matches:
                    failed = prepare_static_filters(matches, radius_km)
                    if failed:
                        st.warning(
                            f"Slope or wildlife data could not be downloaded for {failed} stations; "
                            "they are skipped for now. Reload the page to retry."
                        )
                    spots = best_spots(
                        tuple(sorted((station["lat"], station["lon"]) for station in matches)),
                        radius_km, minimum_snow, snow_timepoint, max_danger, bulletin_key,
                    )
                try:
                    accommodation_items, accommodation_key, failed_sources = fetch_accommodations()
                    if failed_sources:
                        st.warning(
                            "Accommodation data could not be loaded from " + " and ".join(failed_sources)
                            + "; the accommodation check may miss places. Restart the app to retry."
                        )
                    if not accommodation_items:
                        accommodation_key = None
                except (requests.RequestException, ValueError, KeyError) as error:
                    st.warning(f"Could not load accommodation data: {error}")
                if accommodation_key is not None:
                    top_accommodation = {
                        key: accommodations_at(accommodation_key, key[0], key[1]) for key in spots
                    }
                with_bed = sum(1 for found in top_accommodation.values() if found)
                if require_accommodation and accommodation_key is not None:
                    spots = {key: spot for key, spot in spots.items() if top_accommodation.get(key)}

                if snow_timepoint is not None:
                    bed_text = (
                        f" {with_bed} have accommodation at the top station (≤ {TOP_ACCOMMODATION_M} m)."
                        if accommodation_key is not None else ""
                    )
                    st.caption(
                        f"**{len(spots)} igloo spots**, one per top station where a spot passes every filter."
                        f"{' Showing only those with accommodation at the top station.' if require_accommodation else bed_text} "
                        f"{len(matches)} of {len(top_stations)} top stations have ≥ {minimum_snow} cm snow "
                        f"within {radius_km} km. Distances are straight line, not walking distance."
                    )

                if matches and not spots:
                    st.info(
                        f"No spot passes every filter at avalanche danger ≤ {max_danger} "
                        f"{DANGER_NAMES[max_danger]}. Check the bulletin regions overlay; you can raise the "
                        "acceptable danger level, with care, or lower the snow depth."
                    )

                fitting = [station for station in matches if (station["lat"], station["lon"]) in spots]
                cableway_layer = folium.FeatureGroup(name="Igloo spots and their cableways", show=True)
                radius_layer = folium.FeatureGroup(name="Search radius", show=False)

                fitting_lines = [line for station in fitting for line in station["lines"]]
                if fitting_lines:
                    folium.PolyLine(
                        fitting_lines,
                        color="#94A3B8",
                        weight=2,
                        opacity=0.7,
                        dash_array="8 6",
                    ).add_to(cableway_layer)

                for station in fitting:
                    spot = spots[(station["lat"], station["lon"])]
                    station_point = [station["lat"], station["lon"]]
                    beds = top_accommodation.get((station["lat"], station["lon"]), [])
                    if accommodation_key is None:
                        bed_line = "Accommodation: not checked"
                    elif beds:
                        bed_line = f"🛏 At the top station: {beds[0]['name']} ({beds[0]['kind'].lower()})"
                        if len(beds) > 1:
                            bed_line += f" +{len(beds) - 1} more"
                    else:
                        bed_line = f"No accommodation within {TOP_ACCOMMODATION_M} m of the top station"
                    spot_point = [spot["lat"], spot["lon"]]

                    folium.PolyLine(
                        [station_point, spot_point],
                        color="#7DD3FC",
                        weight=2.5,
                        opacity=0.9,
                    ).add_to(cableway_layer)

                    folium.CircleMarker(
                        location=station_point,
                        radius=4,
                        color="#0F172A",
                        weight=1.5,
                        fill=True,
                        fill_color="#E2E8F0",
                        fill_opacity=1,
                        tooltip=f"<b>{station['name']}</b> (top station) · {station['elevation']:.0f} m<br>"
                        f"{bed_line}<br><i>Click for details</i>",
                    ).add_to(cableway_layer)

                    folium.Marker(
                        location=spot_point,
                        icon=folium.DivIcon(
                            html=IGLOO_WITH_BED_ICON_HTML if beds else IGLOO_ICON_HTML,
                            icon_size=(30, 24),
                            icon_anchor=(15, 21),
                        ),
                        tooltip=(
                            f"<b>Igloo spot · {station['name']}</b><br>"
                            f"{spot['distance_m'] / 1000:.1f} km from the top station (straight line)<br>"
                            f"Snow {spot['snow_band']} (model) · avalanche {spot['danger']}<br>"
                            f"{bed_line}<br>"
                            f"Score {spot['score']:.0f} · <i>click for details</i>"
                        ),
                    ).add_to(cableway_layer)

                    folium.Circle(
                        location=station_point,
                        radius=radius_km * 1000,
                        color="#16A34A",
                        fill=True,
                        fill_color="#16A34A",
                        fill_opacity=0.06,
                        weight=1,
                        interactive=False,
                    ).add_to(radius_layer)

                radius_layer.add_to(m)
                cableway_layer.add_to(m)
            except (requests.RequestException, ValueError, KeyError) as error:
                st.error(f"Could not refresh cableway network: {error}")

        folium.LayerControl(position="topright").add_to(m)
        m.fit_bounds(SWISS_BOUNDS)

        selected_key = st.session_state.get("selected_station")
        match_by_key = {(station["lat"], station["lon"]): station for station in matches}
        top_by_key = {(station["lat"], station["lon"]): station for station in top_stations}
        selected = match_by_key.get(selected_key) or top_by_key.get(selected_key)

        # Candidates for the selected station go in a layer that streamlit-folium adds
        # without reloading the map, so the current zoom and position are kept.
        candidate_result = None
        candidate_layer = folium.FeatureGroup(name="Igloo spot candidates")
        if selected is not None and snow_timepoint is not None:
            try:
                candidate_result = generate_candidates(
                    selected["lat"], selected["lon"], radius_km, minimum_snow, snow_timepoint,
                    max_danger, bulletin_key,
                )
            except (requests.RequestException, ValueError, KeyError, OSError) as error:
                st.error(f"Could not generate candidates: {error}")

        if candidate_result:
            candidates = candidate_result[0]
            for rank, candidate in enumerate(candidates, start=1):
                tooltip = (
                    f"<b>#{rank}</b> · score {candidate['score']:.0f}<br>"
                    f"{candidate['distance_m'] / 1000:.1f} km from station (straight line)<br>"
                    f"Snow {candidate['snow_band']} (model)"
                )
                if rank == 1 and selected_key in spots:
                    continue  # the igloo icon already marks the best spot
                if rank <= TOP_CANDIDATES:
                    folium.Marker(
                        location=[candidate["lat"], candidate["lon"]],
                        tooltip=tooltip,
                        icon=folium.DivIcon(
                            html=(
                                '<div style="background:#1D4ED8;color:#fff;border:2px solid #fff;'
                                "border-radius:50%;width:22px;height:22px;line-height:18px;"
                                'text-align:center;font:600 12px sans-serif;box-shadow:0 1px 3px #0006">'
                                f"{rank}</div>"
                            ),
                            icon_size=(22, 22),
                            icon_anchor=(11, 11),
                        ),
                    ).add_to(candidate_layer)
                else:
                    folium.CircleMarker(
                        location=[candidate["lat"], candidate["lon"]],
                        radius=3,
                        color="#3B82F6",
                        weight=1,
                        fill=True,
                        fill_opacity=0.7,
                        tooltip=tooltip,
                    ).add_to(candidate_layer)

        map_state = st_folium(
            m,
            width=None,
            height=650,
            returned_objects=["last_object_clicked"],
            feature_group_to_add=candidate_layer,
            key="main_map",
        )

        # A click on an igloo or its top-station dot selects that station; other clicks are ignored.
        clicked = (map_state or {}).get("last_object_clicked")
        click_targets = [
            ({"lat": spot["lat"], "lon": spot["lon"]}, key) for key, spot in spots.items()
        ] + [
            ({"lat": station["lat"], "lon": station["lon"]}, (station["lat"], station["lon"]))
            for station in top_stations
        ]
        if clicked and clicked != st.session_state.get("last_click") and click_targets:
            st.session_state["last_click"] = clicked
            point = {"lat": clicked["lat"], "lon": clicked["lng"]}
            target, target_key = min(click_targets, key=lambda item: approximate_km(item[0], point))
            if approximate_km(target, point) <= 0.05 and target_key != selected_key:
                st.session_state["selected_station"] = target_key
                st.rerun()

with detail_column:
    if selected is None:
        st.subheader("Details")
        st.info("Click an igloo or its top station on the map to see details and more candidate spots.")
    else:
        render_station_details(
            selected,
            is_match=selected_key in match_by_key,
            snow_timepoint=snow_timepoint,
            minimum_snow=minimum_snow,
            radius_km=radius_km,
            bulletin_key=bulletin_key,
            accommodation_key=accommodation_key,
        )
        render_candidates(selected, candidate_result)
        if st.button("Clear selection"):
            del st.session_state["selected_station"]
            st.rerun()

st.divider()
