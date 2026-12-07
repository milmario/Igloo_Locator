"""Terrain data from swisstopo: wildlife rest zones, slopes over 30°, height profiles, land cover."""
import io
import json

import numpy as np
import requests
import shapely
import shapely.geometry
from PIL import Image

from iglu.config import HTTP_HEADERS, IDENTIFY_URL

SLOPE_WMS_URL = "https://wms.geo.admin.ch/"
SLOPE_LAYER = "ch.swisstopo.hangneigung-ueber_30"
WILDLIFE_LAYER = "ch.bafu.wrz-wildruhezonen_portal"


def fetch_wildlife_zones(easting, northing, radius_m):
    """Wildlife rest zones (FOEN/cantons) intersecting the box, as LV95 shapely geometries.

    Returns (zones, truncated); the service returns at most 200 zones per request.
    """
    response = requests.get(
        IDENTIFY_URL,
        params={
            "geometryType": "esriGeometryEnvelope",
            "geometry": f"{easting - radius_m},{northing - radius_m},{easting + radius_m},{northing + radius_m}",
            "layers": f"all:{WILDLIFE_LAYER}",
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
    Pixels are at least 10 m, and the image at most 2000 pixels wide.
    """
    pixel_m = max(10.0, 2 * radius_m / 2000)
    size = int(round(2 * radius_m / pixel_m))
    response = requests.get(
        SLOPE_WMS_URL,
        params={
            "SERVICE": "WMS",
            "VERSION": "1.3.0",
            "REQUEST": "GetMap",
            "LAYERS": SLOPE_LAYER,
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


PROFILE_URL = "https://api3.geo.admin.ch/rest/services/profile.json"
LANDCOVER_LAYER = "ch.swisstopo.vec200-landcover"


def fetch_height_profile(start, end, step_m):
    """Terrain heights (swisstopo, 2 m model where available) every step_m from start to end.

    `start` and `end` are LV95 (easting, northing). Returns a list of heights, first at start.
    """
    length = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
    response = requests.get(
        PROFILE_URL,
        params={
            "geom": json.dumps({"type": "LineString", "coordinates": [list(start), list(end)]}),
            "sr": 2056,
            "nb_points": int(round(length / step_m)) + 1,
            "distinct_points": "true",
        },
        headers=HTTP_HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    return [float(point["alts"]["COMB"]) for point in response.json()]


def fetch_landcover(easting, northing):
    """swissTLMRegio land cover at a point (1:200 000), e.g. "Gletscher" or "See".

    Returns a list of (class, name); empty where the layer has no area (open land).
    """
    response = requests.get(
        IDENTIFY_URL,
        params={
            "geometryType": "esriGeometryPoint",
            "geometry": f"{easting},{northing}",
            "layers": f"all:{LANDCOVER_LAYER}",
            "sr": 2056,
            "returnGeometry": "false",
            "tolerance": 0,
            "imageDisplay": "100,100,96",
            "mapExtent": f"{easting - 50},{northing - 50},{easting + 50},{northing + 50}",
        },
        headers=HTTP_HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    return [
        (result.get("attributes", {}).get("objval"), result.get("attributes", {}).get("objname1"))
        for result in response.json().get("results", [])
    ]
