"""Spot check: evaluate any point the user clicks on the map.

Runs the same filters as the candidate grid (candidates.py) on that one point, says which
pass and why, and adds what the grid does not use yet:
- the slope and aspect at the spot, from swisstopo height profiles
- steep terrain above the spot that an avalanche could come from (rough alpha-angle rule)
- whether the bulletin's danger level applies at the spot's elevation
- land cover (glacier, lake, forest) at 1:200 000
- the nearest top stations and places to stay

All distances are straight line, not walking distance.
"""
import math
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import requests
import shapely
import streamlit as st

from iglu.config import (
    BULLETIN_TREELINE_M,
    PROFILE_STEP_M,
    SLOPE_ABOVE_ALPHA_DEG,
    SLOPE_ABOVE_SEARCH_M,
    SPOT_CHECK_STATIONS,
    STEEP_CONTEXT_M,
    STEEP_EXCLUSION_M,
)
from iglu.geo import WGS84_TO_LV95, box_counts
from iglu.sources.avalanche import DANGER_NAMES, avalanche_levels_at, avalanche_region_index, danger_label
from iglu.sources.border import swiss_border
from iglu.sources.snow import snow_band_at
from iglu.sources.terrain import fetch_height_profile, fetch_landcover, fetch_steep_mask, fetch_wildlife_zones

# Compass directions of the 8 terrain profiles, as (name, east component, north component).
DIRECTIONS = [
    ("N", 0, 1), ("NE", 1, 1), ("E", 1, 0), ("SE", 1, -1),
    ("S", 0, -1), ("SW", -1, -1), ("W", -1, 0), ("NW", -1, 1),
]

# swissTLMRegio land-cover classes worth a word, in English. Others are shown as published.
LANDCOVER_NAMES = {
    "Gletscher": "glacier",
    "See": "lake",
    "Stausee": "reservoir",
    "Wald": "forest",
    "Siedl": "built-up area",
    "Fels": "rock",
    "Geroell": "scree",
    "Sumpf": "wetland",
}
LANDCOVER_WARNINGS = {"Gletscher", "See", "Stausee", "Wald", "Siedl", "Sumpf"}


def compass(degrees):
    return DIRECTIONS[int(((degrees % 360) + 22.5) // 45) % 8][0]


# ---------------------------------------------------------------- terrain (downloaded, cached)

@st.cache_data(ttl=30 * 24 * 3600, show_spinner="Checking the terrain around the spot…", max_entries=200)
def terrain_around(easting, northing):
    """Height profiles in 8 directions and the ≥ 30° slope raster around a point (LV95).

    Static data, so cached for 30 days. Returns
      profiles  {direction: heights every PROFILE_STEP_M from the spot outwards}
      steep     boolean raster (row 0 north), pixel_m, covering ± SLOPE_ABOVE_SEARCH_M
    """
    def profile(direction):
        name, east, north = direction
        length = math.hypot(east, north)
        end = (
            easting + east / length * SLOPE_ABOVE_SEARCH_M,
            northing + north / length * SLOPE_ABOVE_SEARCH_M,
        )
        return name, fetch_height_profile((easting, northing), end, PROFILE_STEP_M)

    with ThreadPoolExecutor(max_workers=8) as pool:
        profiles = dict(pool.map(profile, DIRECTIONS))
    steep, pixel_m = fetch_steep_mask(easting, northing, SLOPE_ABOVE_SEARCH_M)
    return {"profiles": profiles, "steep": steep, "pixel_m": pixel_m}


@st.cache_data(ttl=30 * 24 * 3600, show_spinner=False, max_entries=200)
def wildlife_zone_at(easting, northing):
    """The wildlife rest zone containing the point (dict without geometry), or None."""
    zones, _ = fetch_wildlife_zones(easting, northing, 5)
    point = shapely.Point(easting, northing)
    for zone in zones:
        if zone["geometry"].contains(point):
            return {key: value for key, value in zone.items() if key != "geometry"}
    return None


@st.cache_data(ttl=30 * 24 * 3600, show_spinner=False, max_entries=200)
def landcover_at(easting, northing):
    return fetch_landcover(easting, northing)


# ---------------------------------------------------------------- terrain rules

def slope_at_spot(profiles):
    """(slope °, downhill aspect as compass name) over a 2 × 2 PROFILE_STEP_M baseline."""
    i = 2
    dz_east = (profiles["E"][i] - profiles["W"][i]) / (2 * i * PROFILE_STEP_M)
    dz_north = (profiles["N"][i] - profiles["S"][i]) / (2 * i * PROFILE_STEP_M)
    slope = math.degrees(math.atan(math.hypot(dz_east, dz_north)))
    aspect = compass(math.degrees(math.atan2(-dz_east, -dz_north)))
    return slope, aspect


def steep_near_spot(steep, pixel_m):
    """The grid filter's slope test at the centre of the raster: (steep within STEEP_EXCLUSION_M, share within STEEP_CONTEXT_M)."""
    centre_row, centre_col = steep.shape[0] // 2, steep.shape[1] // 2
    near_k = max(1, int(round(STEEP_EXCLUSION_M / pixel_m)))
    wide_k = max(1, int(round(STEEP_CONTEXT_M / pixel_m)))
    near = box_counts(steep, near_k)[centre_row, centre_col] > 0
    share = box_counts(steep, wide_k)[centre_row, centre_col] / (2 * wide_k + 1) ** 2
    return bool(near), float(share)


def slope_above(profiles, steep, pixel_m, elevation):
    """Steep terrain (≥ 30°) higher than the spot along the 8 profiles, worst per direction.

    For each profile point on steep terrain and above the spot, the angle of the line from
    the spot up to it (alpha angle). Returns a list of
    {direction, distance_m, above_m, alpha_deg, reaches} sorted by alpha, steepest first;
    `reaches` is alpha ≥ SLOPE_ABOVE_ALPHA_DEG.
    """
    size = steep.shape[0]
    centre = size / 2
    found = []
    for name, east, north in DIRECTIONS:
        length = math.hypot(east, north)
        worst = None
        for step, height in enumerate(profiles[name][1:], start=1):
            distance = step * PROFILE_STEP_M
            column = int(centre + east / length * distance / pixel_m)
            row = int(centre - north / length * distance / pixel_m)
            if not (0 <= row < size and 0 <= column < size) or not steep[row, column]:
                continue
            above = height - elevation
            if above <= 0:
                continue
            alpha = math.degrees(math.atan2(above, distance))
            if worst is None or alpha > worst["alpha_deg"]:
                worst = {"direction": name, "distance_m": distance, "above_m": above, "alpha_deg": alpha}
        if worst:
            worst["reaches"] = worst["alpha_deg"] >= SLOPE_ABOVE_ALPHA_DEG
            found.append(worst)
    found.sort(key=lambda item: -item["alpha_deg"])
    return found


# ---------------------------------------------------------------- avalanche rules

def bound_metres(bound, treeline_m):
    """Elevation bound from the bulletin as metres; "treeline" uses the given estimate."""
    if bound is None:
        return None
    if str(bound).lower() == "treeline":
        return treeline_m
    try:
        return float(bound)
    except ValueError:
        return None


def applies_at(item, elevation, treeline_m=BULLETIN_TREELINE_M):
    """True/False whether a rating or problem's elevation band includes the spot's elevation."""
    lower = bound_metres(item.get("lower"), treeline_m)
    upper = bound_metres(item.get("upper"), treeline_m)
    return (lower is None or elevation >= lower) and (upper is None or elevation < upper)


def band_text(item):
    lower, upper = item.get("lower"), item.get("upper")
    if lower and upper:
        return f"{lower}–{upper} m"
    if lower:
        return f"above {lower} m" if str(lower).isdigit() else f"above the {lower}"
    if upper:
        return f"below {upper} m" if str(upper).isdigit() else f"below the {upper}"
    return "all elevations"


# ---------------------------------------------------------------- the check

def nearest_top_stations(top_stations, easting, northing, count=SPOT_CHECK_STATIONS):
    """The `count` nearest top stations with straight-line distance_m, nearest first."""
    if not top_stations:
        return []
    xs, ys = WGS84_TO_LV95.transform(
        [station["lon"] for station in top_stations], [station["lat"] for station in top_stations]
    )
    distance = np.hypot(np.asarray(xs) - easting, np.asarray(ys) - northing)
    order = np.argsort(distance)[:count]
    return [dict(top_stations[index], distance_m=float(distance[index])) for index in order]


def check_spot(lat, lon, top_stations, snow_timepoint, minimum_snow, max_danger, radius_km, bulletin_key):
    """Evaluate one point. Returns a dict with the filter results and the extra information.

    `checks` is the list shown as the verdict: {label, ok (True/False/None = unknown), detail}.
    The first six are the igloo-spot filters in candidates.py; later ones are not filters yet.
    """
    easting, northing = WGS84_TO_LV95.transform(lon, lat)
    easting, northing = round(easting), round(northing)
    result = {"lat": lat, "lon": lon, "checks": [], "errors": []}
    checks = result["checks"]

    def add(label, ok, detail, filter_=True):
        checks.append({"label": label, "ok": ok, "detail": detail, "filter": filter_})

    # Inside Switzerland.
    inside = bool(shapely.contains_xy(swiss_border(), lon, lat))
    add("Inside Switzerland", inside, "" if inside else "The snow map, bulletin and wildlife zones only cover Switzerland.")

    # Nearest top stations (straight line).
    stations = nearest_top_stations(top_stations, easting, northing)
    result["stations"] = stations
    if stations:
        nearest = stations[0]
        within = nearest["distance_m"] <= radius_km * 1000
        add(
            f"Within {radius_km} km of a top station",
            within,
            f"{nearest['name']}, {nearest['distance_m'] / 1000:.2f} km (straight line)",
        )
    else:
        add(f"Within {radius_km} km of a top station", None, "Cableway stations not loaded.")

    # Wildlife rest zone.
    try:
        zone = wildlife_zone_at(easting, northing)
        result["wildlife_zone"] = zone
        add(
            "Outside wildlife rest zones",
            zone is None,
            "" if zone is None else f"{zone['name']}" + (f", {zone['period']}" if zone.get("period") else ""),
        )
    except (requests.RequestException, ValueError, KeyError) as error:
        add("Outside wildlife rest zones", None, f"Could not check: {error}")

    # Terrain: slope at the spot, the grid's slope filter, and slopes above.
    terrain = None
    try:
        terrain = terrain_around(easting, northing)
    except (requests.RequestException, ValueError, KeyError) as error:
        result["errors"].append(f"Terrain could not be loaded: {error}")
    if terrain:
        profiles = terrain["profiles"]
        elevation = float(np.mean([heights[0] for heights in profiles.values()]))
        result["elevation"] = elevation
        result["slope_deg"], result["aspect"] = slope_at_spot(profiles)
        near, share = steep_near_spot(terrain["steep"], terrain["pixel_m"])
        result["steep_share"] = share
        add(
            f"No slope ≥ 30° within {STEEP_EXCLUSION_M} m",
            not near,
            f"{share:.0%} of the ground within {STEEP_CONTEXT_M} m is ≥ 30°",
        )
    else:
        add(f"No slope ≥ 30° within {STEEP_EXCLUSION_M} m", None, "Terrain not loaded.")

    # Snow.
    if snow_timepoint is None:
        add(f"Snow ≥ {minimum_snow} cm (model)", None, "Snow map not loaded.")
    else:
        band = snow_band_at(snow_timepoint, lat, lon) if inside else None
        result["snow_band"] = band
        if band is None:
            add(f"Snow ≥ {minimum_snow} cm (model)", False, "No snow on the map here.")
        else:
            lower, upper = band
            text = f"{lower}–{upper} cm" if upper else f"≥ {lower} cm"
            add(f"Snow ≥ {minimum_snow} cm (model)", lower >= minimum_snow, f"Map class {text}")

    # Avalanche danger of the region, and whether it applies at this elevation.
    if bulletin_key is None:
        add(f"Avalanche danger ≤ {max_danger} (region)", None, "Bulletin not loaded.")
    else:
        levels, region_of = avalanche_levels_at(bulletin_key, [lat], [lon])
        if region_of[0] < 0:
            add(f"Avalanche danger ≤ {max_danger} (region)", False, "No SLF warning region here.")
        else:
            region = avalanche_region_index(bulletin_key)[1][region_of[0]]
            result["region"] = region
            add(
                f"Avalanche danger ≤ {max_danger} {DANGER_NAMES[max_danger]} (region)",
                region["level"] <= max_danger,
                f"{region['names']}: {danger_label(region['level'], region['subdivision'])}",
            )
            if "elevation" in result:
                elevation = result["elevation"]
                applying = [
                    rating for rating in region["ratings"] if applies_at(rating, elevation)
                ] or region["ratings"]
                level_here = max((rating["level"] for rating in applying), default=region["level"])
                result["level_here"] = level_here
                result["problems_here"] = [
                    problem for problem in region["problem_details"] if applies_at(problem, elevation)
                ]

    # Not filters yet: slope above the spot, land cover.
    if terrain and "elevation" in result:
        above = slope_above(profiles, terrain["steep"], terrain["pixel_m"], result["elevation"])
        result["slope_above"] = above
        reaching = [item for item in above if item["reaches"]]
        if reaching:
            worst = reaching[0]
            detail = (
                f"Steep slope {worst['direction']}, {worst['distance_m']:.0f} m away and "
                f"{worst['above_m']:.0f} m higher (line at {worst['alpha_deg']:.0f}°)"
            )
        elif above:
            detail = f"Steep slopes higher up, but the lines to them are below {SLOPE_ABOVE_ALPHA_DEG}°"
        else:
            detail = f"No slope ≥ 30° higher than the spot within {SLOPE_ABOVE_SEARCH_M} m"
        add("No avalanche slope above the spot", not reaching, detail, filter_=False)

    try:
        cover = landcover_at(easting, northing)
        result["landcover"] = cover
        bad = [(kind, name) for kind, name in cover if kind in LANDCOVER_WARNINGS]
        detail = ", ".join(
            LANDCOVER_NAMES.get(kind, kind or "?") + (f" ({name})" if name and name != "N_A" else "")
            for kind, name in cover
        ) or "Open land"
        add("Not on glacier, lake or in forest (1:200 000)", not bad, detail, filter_=False)
    except (requests.RequestException, ValueError, KeyError) as error:
        add("Not on glacier, lake or in forest (1:200 000)", None, f"Could not check: {error}", filter_=False)

    return result
