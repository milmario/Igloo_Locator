"""Igloo spot candidates around a top station: the grid, the filters, and the score.

For one station (evaluate_grid):
1. Lay a grid of points CANDIDATE_SPACING_M apart within the radius.
2. Remove points outside Switzerland (the snow model, wildlife zones and the
   bulletin only cover Switzerland).
3. Remove points inside a wildlife rest zone.
4. Remove points with terrain ≥ 30° within STEEP_EXCLUSION_M.
5. Remove points with less snow than the minimum (MeteoSwiss model class).
6. Remove points whose avalanche warning region is above the limit, or that are in
   no warning region at all.
7. Score what is left (see config.py) and sort, best first.

Steps 3 and 4 use static data that is downloaded once per station and radius and saved
in cache/grids/. Steps 5 and 6 use today's data and run on every change.
All distances are straight line, not walking distance.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import requests
import shapely
import streamlit as st
from shapely import STRtree

from iglu.config import (
    CACHE_DIR,
    CANDIDATE_SPACING_M,
    SCORE_WEIGHT_CLOSENESS,
    SCORE_WEIGHT_GENTLE,
    SCORE_WEIGHT_SNOW,
    SNOW_BANDS,
    SNOW_BONUS_FULL_BANDS,
    STEEP_CONTEXT_M,
    STEEP_EXCLUSION_M,
)
from iglu.geo import LV95_TO_WGS84, WGS84_TO_LV95, box_counts, lv95_to_lv03, points_in_tree
from iglu.sources.avalanche import DANGER_NAMES, avalanche_levels_at, avalanche_region_index, danger_label
from iglu.sources.border import swiss_border
from iglu.sources.snow import snow_area_index
from iglu.sources.terrain import fetch_steep_mask, fetch_wildlife_zones

GRID_CACHE_DIR = CACHE_DIR / "grids"


# ---------------------------------------------------------------- step 1: the grid

def station_grid(station_lat, station_lon, radius_km):
    """Candidate grid (CANDIDATE_SPACING_M spacing) within radius_km of a station.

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
    lons, lats = LV95_TO_WGS84.transform(xs, ys)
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


# ---------------------------------------------------------------- steps 3 and 4: static flags

def static_filter_path(station_lat, station_lon, radius_km):
    return GRID_CACHE_DIR / f"{station_lat:.5f}_{station_lon:.5f}_{radius_km}km.npz"


def static_filters(station_lat, station_lon, radius_km):
    """Wildlife-zone and slope flags for a station's grid. Downloaded once, then read from disk.

    Returns arrays aligned with station_grid():
      in_zone      point is inside a wildlife rest zone
      steep_near   terrain ≥ 30° within STEEP_EXCLUSION_M
      steep_share  share of terrain ≥ 30° within STEEP_CONTEXT_M (0 to 1)
      zones_truncated  the zone service hit its 200-result limit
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
    easting, northing = grid["easting"], grid["northing"]
    xs, ys = grid["xs"], grid["ys"]
    # Margin so the slope around the outermost points (or the station, at radius 0) is covered too.
    box_m = grid["radius_m"] + STEEP_CONTEXT_M

    zones, zones_truncated = fetch_wildlife_zones(easting, northing, box_m)
    in_zone = np.zeros(len(xs), dtype=bool)
    if zones:
        zone_tree = STRtree([zone["geometry"] for zone in zones])
        hit_points, _ = zone_tree.query(shapely.points(xs, ys), predicate="intersects")
        in_zone[np.unique(hit_points)] = True

    # Pixel row/column of each grid point in the slope raster (row 0 is the north edge).
    steep, pixel_m = fetch_steep_mask(easting, northing, box_m)
    columns = np.clip(((xs - (easting - box_m)) / pixel_m).astype(int), 0, steep.shape[1] - 1)
    rows = np.clip((((northing + box_m) - ys) / pixel_m).astype(int), 0, steep.shape[0] - 1)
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


def missing_static_filters(stations, radius_km):
    """Stations whose slope and wildlife flags for this radius are not on disk yet."""
    return [
        station for station in stations
        if not static_filter_path(station["lat"], station["lon"], radius_km).exists()
    ]


def download_static_filters(stations, radius_km, on_progress=None):
    """Download slope and wildlife flags for these stations, 6 at a time.

    Calls on_progress(done, total) after each station. Returns the number that failed.
    """
    failed = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [
            pool.submit(static_filters, station["lat"], station["lon"], radius_km)
            for station in stations
        ]
        for done, future in enumerate(as_completed(futures), start=1):
            try:
                future.result()
            except (requests.RequestException, ValueError, KeyError, OSError):
                failed += 1
            if on_progress:
                on_progress(done, len(stations))
    return failed


# ---------------------------------------------------------------- all steps for one station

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
    funnel = [(f"Grid points ({CANDIDATE_SPACING_M} m spacing)", len(xs))]

    # Step 2. Inside Switzerland: snow model, wildlife zones and the SLF bulletin only cover Switzerland.
    in_switzerland = shapely.contains_xy(swiss_border(), lons, lats)
    if not in_switzerland.all():
        funnel.append(("Inside Switzerland", int(in_switzerland.sum())))

    # The saved static filters run first, so the slower snow and avalanche lookups
    # only touch points that are still in the running.
    keep = in_switzerland.copy()

    # Step 3. Outside wildlife rest zones.
    if bool(static["zones_truncated"]):
        notes.append("Wildlife zone service hit its 200-result limit; some zones may be missing.")
    keep &= ~static["in_zone"]
    funnel.append(("Outside wildlife rest zones", int(keep.sum())))

    # Step 4. No slope ≥ 30° within STEEP_EXCLUSION_M; the steep share feeds the score.
    steep_share = static["steep_share"]
    keep &= ~static["steep_near"]
    funnel.append((f"No slope ≥ 30° within {STEEP_EXCLUSION_M} m", int(keep.sum())))

    # Step 5. Snow class per point (MeteoSwiss model, LV03), deepest class first, down to the minimum.
    # band = index into SNOW_BANDS, or -1 if below the minimum.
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

    # Step 6. Avalanche danger of the warning region (highest level in the region, all elevations/aspects).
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

    # Step 7. Score (weights in config.py).
    snow_bonus = np.clip((band - min_index) / SNOW_BONUS_FULL_BANDS, 0, 1)
    score = 100 * (
        SCORE_WEIGHT_CLOSENESS * (1 - distance / max(radius_m, 1))  # radius can be 0
        + SCORE_WEIGHT_SNOW * snow_bonus
        + SCORE_WEIGHT_GENTLE * (1 - steep_share)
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
    """Cached evaluate_grid, for the selected station's details panel."""
    return evaluate_grid(
        station_lat, station_lon, radius_km, minimum_snow, snow_timepoint, max_danger, bulletin_key
    )


@st.cache_data(ttl=24 * 3600, show_spinner="Placing igloo spots…")
def best_spots(station_keys, radius_km, minimum_snow, snow_timepoint, max_danger, bulletin_key):
    """Best-scoring candidate per station, as {station_key: candidate}. Stations without one are left out.

    Expects the static filters to be downloaded already, so nothing is downloaded here;
    stations without them are skipped.
    """
    spots = {}
    for lat, lon in station_keys:
        if not static_filter_path(lat, lon, radius_km).exists():
            continue
        candidates, _, _ = evaluate_grid(lat, lon, radius_km, minimum_snow, snow_timepoint, max_danger, bulletin_key)
        if candidates:
            spots[(lat, lon)] = candidates[0]
    return spots
