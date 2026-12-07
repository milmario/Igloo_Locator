"""Coordinate systems and small geometry helpers.

Three coordinate systems are in use:
- WGS84 (EPSG:4326): latitude/longitude, used by the map and OpenStreetMap.
- LV95 (EPSG:2056): Swiss metres, used by swisstopo services and the candidate grid.
- LV03 (EPSG:21781): older Swiss metres, used by the MeteoSwiss snow map and the snow indexes.
- Web Mercator (EPSG:3857): web-map metres, used by the SLF snow map images.
"""
import numpy as np
import shapely
from pyproj import Transformer

LV95_TO_WGS84 = Transformer.from_crs("EPSG:2056", "EPSG:4326", always_xy=True)
WGS84_TO_LV95 = Transformer.from_crs("EPSG:4326", "EPSG:2056", always_xy=True)
LV03_TO_WGS84 = Transformer.from_crs("EPSG:21781", "EPSG:4326", always_xy=True)
WGS84_TO_LV03 = Transformer.from_crs("EPSG:4326", "EPSG:21781", always_xy=True)
WEB_MERCATOR_TO_LV03 = Transformer.from_crs("EPSG:3857", "EPSG:21781", always_xy=True)
WEB_MERCATOR_TO_WGS84 = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)


def lv95_to_lv03(xs, ys):
    """LV95 → LV03 by the official false-origin shift (accurate to about 1 m)."""
    return np.asarray(xs) - 2_000_000, np.asarray(ys) - 1_000_000


def approximate_km(a, b):
    """Rough straight-line distance in km between two {"lat", "lon"} points.

    111 km per degree of latitude, 76 km per degree of longitude (cos 46.8°).
    Good to a few percent within Switzerland; used for matching and sorting only.
    """
    return (((a["lat"] - b["lat"]) * 111) ** 2 + ((a["lon"] - b["lon"]) * 76) ** 2) ** 0.5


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
