"""How a cableway top station is found, and which ones have enough snow nearby.

Steps (find_top_stations):
1. Each cableway line has two ends. Each end is matched to the nearest mapped OSM
   station within STATION_MATCH_KM, or kept as an "Unnamed cableway station".
2. Lines with both ends outside Switzerland are skipped.
3. Both ends get a swisstopo terrain height (OSM `ele` as fallback).
   The higher end is the top station.
4. Top stations outside Switzerland are dropped.
5. Duplicates (the same place mapped twice) are merged.

Then relevant_top_stations keeps the stations with a snow area of the selected depth
within the radius.
"""
import shapely
import streamlit as st

from iglu.config import (
    DUPLICATE_SAME_NAME_M,
    DUPLICATE_STATION_M,
    STATION_MATCH_KM,
    UNNAMED_STATION_NAMES,
)
from iglu.geo import WGS84_TO_LV03, approximate_km
from iglu.sources.border import swiss_border
from iglu.sources.cableways import fetch_cableway_network
from iglu.sources.heights import height_key, lookup_heights
from iglu.sources.snow import snow_area_index


def merge_duplicate_stations(tops):
    """Merge top stations that are the same place mapped twice in OpenStreetMap.

    Highest first; a station within DUPLICATE_STATION_M of a kept one, or with the same
    real name within DUPLICATE_SAME_NAME_M, is folded into it (lines are combined and the
    lowest bottom station is kept).
    """
    merged = []
    for station in sorted(tops, key=lambda s: -s["elevation"]):
        for kept in merged:
            distance_m = approximate_km(station, kept) * 1000
            same_name = station["name"] == kept["name"] and station["name"] not in UNNAMED_STATION_NAMES
            if distance_m <= DUPLICATE_STATION_M or (same_name and distance_m <= DUPLICATE_SAME_NAME_M):
                kept["lines"].extend(station["lines"])
                kept["bottom_elevation"] = min(kept["bottom_elevation"], station["bottom_elevation"])
                break
        else:
            merged.append(station)
    return merged


@st.cache_data(show_spinner="Looking up cableway station heights from swisstopo (first run only)…")
def find_top_stations(cableways_fetched_at):
    """Find the upper station of every cableway inside Switzerland.

    Returns a list of {lat, lon, name, elevation, bottom_elevation, lines}.
    `cableways_fetched_at` is only a cache key.
    """
    stations, lines, _ = fetch_cableway_network()

    # Step 1: match line ends to mapped stations, using a coarse grid so each end
    # only looks at stations in its own and the neighbouring cells.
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
        # Step 2: skip lines fully abroad before the slow height lookup.
        if not in_switzerland(first) and not in_switzerland(second):
            continue
        pairs.append((first, second, line))

    # Step 3: heights of all line ends, then the higher end is the top station.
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

        # Step 4: the top station itself must be in Switzerland.
        if not in_switzerland(top):
            continue

        entry = tops.setdefault(
            (top["lat"], top["lon"]),
            {**top, "elevation": top_elevation, "bottom_elevation": bottom_elevation, "lines": []},
        )
        entry["bottom_elevation"] = min(entry["bottom_elevation"], bottom_elevation)
        entry["lines"].append(line)

    # Step 5.
    return merge_duplicate_stations(list(tops.values()))


def relevant_top_stations(top_stations, snow_timepoint, minimum_snow, radius_km):
    """Top stations with a snow area of at least `minimum_snow` cm within `radius_km` (straight line).

    Each returned station gets `snow_distance_m`, the distance to the nearest such area (0 = inside).
    """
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
        max_distance=max(radius_km * 1000, 1),  # must be above 0
        return_distance=True,
        all_matches=False,
    )

    relevant = {}
    for station_index, distance in zip(station_indices, distances):
        if station_index not in relevant:
            relevant[station_index] = {**top_stations[station_index], "snow_distance_m": float(distance)}
    return list(relevant.values())
