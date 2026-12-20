"""Snow data: the MeteoSwiss snow-height model map, and measured station values.

- MeteoSwiss snow-height map: modelled (SLF model), 1 × 1 km, in snow-height classes.
  This is what the igloo filters use for today. It is an estimate, not a measurement.
- For a past date the filters use the SLF snow map of that day instead (snow_history.py).
  `snow_area_index` and `snow_band_at` pick the map from the cache key ("snow timepoint").
- MeteoSwiss automatic stations and SLF/IMIS stations: point measurements, shown for
  information only.
"""
import numpy as np
import requests
import shapely
import streamlit as st
from shapely import Polygon, STRtree

from iglu.config import SLF_LOWEST_CLASS_COUNTS_AS, SNOW_BANDS
from iglu.geo import LV03_TO_WGS84, WGS84_TO_LV03, approximate_km
from iglu.sources.snow_history import fetch_slf_snow_map, past_snow_day, slf_snow_polygons_lv03

SNOW_DEPTH_URL = (
    "https://data.geo.admin.ch/ch.meteoschweiz.messwerte-schneehoehe-"
    "automatisch-10min/ch.meteoschweiz.messwerte-schneehoehe-"
    "automatisch-10min_en.json"
)
SLF_IMIS_STATIONS_URL = "https://measurement-api.slf.ch/public/api/imis/stations"
SLF_DAILY_SNOW_URL = "https://measurement-api.slf.ch/public/api/imis/daily-snow"
# Web pages about one station, for links only (code e.g. "WFJ2").
SLF_STATION_PAGE_URL = "https://whiterisk.ch/en/conditions/measurements/station/IMIS/{code}"
SLF_STATION_SHEET_URL = "https://stationdocu.slf.ch/pdf/IMIS_{code}_EN.pdf"
METEOSWISS_HOST = "https://www.meteoschweiz.admin.ch"
METEOSWISS_SNOW_PRODUCT = "product/output/snow/maps/heights"

# Fill colour of each class in the MeteoSwiss map → lower limit of the class (cm).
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


# ---------------------------------------------------------------- measured stations

@st.cache_data(show_spinner=False)
def fetch_snow_depth():
    """MeteoSwiss automatic snow-depth stations (GeoJSON, LV95)."""
    response = requests.get(SNOW_DEPTH_URL, timeout=20)
    response.raise_for_status()
    return response.json()


@st.cache_data(show_spinner=False)
def fetch_slf_snow():
    """SLF/IMIS stations and their latest daily snow values, as (stations, daily_snow)."""
    stations_response = requests.get(SLF_IMIS_STATIONS_URL, timeout=20)
    stations_response.raise_for_status()
    snow_response = requests.get(
        SLF_DAILY_SNOW_URL,
        params={"period_in_days": 1},
        timeout=20,
    )
    snow_response.raise_for_status()
    return stations_response.json(), snow_response.json()


def latest_snow_by_station(daily_snow):
    """{station code: newest measurement}.

    The daily-snow service returns more than one day per station (today and yesterday,
    with yesterday listed last), so the newest `measure_date` is picked explicitly.
    """
    latest = {}
    for item in daily_snow:
        code = item.get("station_code")
        if not code:
            continue
        if code not in latest or str(item.get("measure_date", "")) > str(latest[code].get("measure_date", "")):
            latest[code] = item
    return latest


def nearest_slf_station(lat, lon):
    """Nearest SLF/IMIS station with a snow-height value today, as (km, station, measurement), or None."""
    stations, daily_snow = fetch_slf_snow()
    snow_by_station = latest_snow_by_station(daily_snow)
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


# ---------------------------------------------------------------- MeteoSwiss snow-height map

@st.cache_data(ttl=3600, show_spinner=False)
def fetch_meteo_snow_map():
    """Current MeteoSwiss snow-height map, as (image data with encoded areas, animation metadata)."""
    host = METEOSWISS_HOST
    product = METEOSWISS_SNOW_PRODUCT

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
    """Decode one MeteoSwiss shape into a closed ring of LV03 metre coordinates.

    The format was worked out from the MeteoSwiss web app: (i, j) walk along the edges of
    the km grid, "d" holds the steps as character pairs (offset from "M" = 77), and "o"
    holds the position along each edge in tenths.
    """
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


def meteoswiss_snow_geojson(image_data):
    """All snow areas as WGS84 GeoJSON polygons, each with its colour and class minimum (cm)."""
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


@st.cache_resource(show_spinner=False, max_entries=2 * len(SNOW_BANDS))
def snow_area_index(snow_timepoint, minimum_snow):
    """Spatial index of the snow areas with at least `minimum_snow` cm, in LV03 metres.

    `snow_timepoint` says which map: today's MeteoSwiss map (its picture URL, also the cache
    key so a newer map builds a new index) or the SLF map of a past day (past_snow_timepoint).
    """
    day = past_snow_day(snow_timepoint)
    if day is not None:
        snow_map = fetch_slf_snow_map(day)
        class_cm = snow_map["class_cm"]
        counted_cm = np.where((class_cm >= 0) & (class_cm < SLF_LOWEST_CLASS_COUNTS_AS), SLF_LOWEST_CLASS_COUNTS_AS, class_cm)
        polygons = slf_snow_polygons_lv03(snow_map, counted_cm >= minimum_snow)
        shapely.prepare(polygons)
        return STRtree(polygons) if polygons else None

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


def snow_band_at(snow_timepoint, lat, lon):
    """Return (lower, upper) cm of the snow band at a point, or None below the lowest band."""
    x, y = WGS84_TO_LV03.transform(lon, lat)
    point = shapely.Point(x, y)
    for index in range(len(SNOW_BANDS) - 1, -1, -1):
        tree = snow_area_index(snow_timepoint, SNOW_BANDS[index])
        if tree is not None and len(tree.query(point, predicate="intersects")):
            upper = SNOW_BANDS[index + 1] if index + 1 < len(SNOW_BANDS) else None
            return SNOW_BANDS[index], upper
    return None


def snow_map_label(snow_timepoint):
    """Short description of the map behind `snow_timepoint`, e.g. for headings."""
    day = past_snow_day(snow_timepoint)
    if day is None:
        return "MeteoSwiss model estimate, 1 km"
    return f"SLF model estimate, 250 m, {day:%d.%m.%Y}"
