"""SLF avalanche bulletin: warning regions and their danger level.

Only the region's highest level is used, for all elevations and aspects. The bulletin's
elevation and aspect details are not evaluated yet.
"""
import datetime
from typing import NamedTuple

import numpy as np
import requests
import shapely
import shapely.geometry
import streamlit as st
from shapely import STRtree

from iglu.config import HTTP_HEADERS

AVALANCHE_BULLETIN_URL = "https://aws.slf.ch/api/bulletin/caaml/en/geojson"
DANGER_LEVELS = {"low": 1, "moderate": 2, "considerable": 3, "high": 4, "very_high": 5}
DANGER_NAMES = {1: "low", 2: "moderate", 3: "considerable", 4: "high", 5: "very high"}


class BulletinKey(NamedTuple):
    """Identifies a loaded bulletin; used as cache key by everything derived from it."""
    day: str | None   # ISO date of a past bulletin, None for the current one
    published: str    # publication time (ISO)


@st.cache_data(show_spinner="Loading SLF avalanche bulletin…", max_entries=16)
def fetch_avalanche_bulletin(day=None):
    """SLF avalanche bulletin (CAAML as GeoJSON).

    day=None: the current bulletin, refreshed only by the manual refresh button.
    day="YYYY-MM-DD": the bulletin that was valid at noon (UTC) that day, from the SLF
    archive (`activeAt`, the same request the White Risk app makes; checked back to 2024).
    """
    params = {"activeAt": f"{day}T12:00:00.000Z"} if day else None
    response = requests.get(AVALANCHE_BULLETIN_URL, params=params, headers=HTTP_HEADERS, timeout=60)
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

    `publication_key` is a BulletinKey: which bulletin, and the cache key so a new bulletin
    builds a new index.
    """
    bulletin = fetch_avalanche_bulletin(publication_key.day)
    regions = []
    for feature in bulletin.get("features", []):
        properties = feature.get("properties", {})
        try:
            geometry = shapely.make_valid(shapely.geometry.shape(feature["geometry"]))
        except (KeyError, ValueError, TypeError):
            continue
        ratings = properties.get("dangerRatings") or []
        # A region can have several ratings (e.g. above/below an elevation); take the highest.
        levels = [DANGER_LEVELS.get(rating.get("mainValue"), 0) for rating in ratings]
        level = max(levels) if levels else 0
        subdivision = None
        for rating in ratings:
            if DANGER_LEVELS.get(rating.get("mainValue"), 0) == level:
                subdivision = rating.get("customData", {}).get("CH", {}).get("subdivision")
        problems = []
        problem_details = []
        for problem in properties.get("avalancheProblems") or []:
            text = problem.get("customData", {}).get("CH", {}).get("coreZoneText")
            label = problem.get("problemType", "").replace("_", " ")
            entry = f"{label}: {text}" if text else label
            if entry and entry not in problems:
                problems.append(entry)
            elevation = problem.get("elevation") or {}
            problem_details.append({
                "type": label,
                "level": DANGER_LEVELS.get(problem.get("dangerRatingValue"), 0),
                "subdivision": problem.get("customData", {}).get("CH", {}).get("subdivision"),
                "lower": elevation.get("lowerBound"),
                "upper": elevation.get("upperBound"),
                "aspects": problem.get("aspects") or [],
                "period": problem.get("validTimePeriod"),
            })
        rating_details = []
        for rating in ratings:
            elevation = rating.get("elevation") or {}
            rating_details.append({
                "level": DANGER_LEVELS.get(rating.get("mainValue"), 0),
                "subdivision": rating.get("customData", {}).get("CH", {}).get("subdivision"),
                "lower": elevation.get("lowerBound"),
                "upper": elevation.get("upperBound"),
                "period": rating.get("validTimePeriod"),
            })
        regions.append({
            "geometry": geometry,
            "names": ", ".join(region.get("name", "") for region in properties.get("regions", [])),
            "level": level,
            "subdivision": subdivision,
            "problems": problems,
            # Per rating / problem: level and the elevation band (bounds are metres as text,
            # or "treeline") and aspects it applies to, as published.
            "ratings": rating_details,
            "problem_details": problem_details,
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
    """E.g. "3− considerable"; level 0 means the region is not rated today."""
    if level == 0:
        return "not rated"
    suffix = {"plus": "+", "minus": "−"}.get(subdivision, "")
    return f"{level}{suffix} {DANGER_NAMES[level]}"


def avalanche_levels_at(publication_key, lats, lons):
    """Highest danger level (0 = not rated) of the warning region at each point, plus region indices (-1 = none)."""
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
