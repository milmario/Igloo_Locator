"""Past snow conditions: the SLF snow-depth map of a chosen day, and what stations measured that day.

- SLF snow-depth map ("HS1D-v2"): the map SLF shows in its White Risk app, modelled by the
  SLF operational snow-hydrological service (OSHD) at 250 m. It can be loaded by date from
  2024-04-15, with gaps. This is not a documented service (see DATA_SOURCES.md), so each day
  is downloaded once and kept in cache/history/.
- Station measurements of a day: SLF IMIS stations and SLF study plots (measurement-data.slf.ch),
  MeteoSwiss automatic and manual stations (open government data). Kept in cache/history/.

Only downloading, decoding and caching happens here; which areas count is decided by the
caller (iglu/sources/snow.py builds the filter index from these classes).
"""
import datetime
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import requests
import shapely
import streamlit as st
from contourpy import FillType, contour_generator
from PIL import Image

from iglu.config import CACHE_DIR, HTTP_HEADERS
from iglu.geo import WEB_MERCATOR_TO_LV03, WEB_MERCATOR_TO_WGS84, approximate_km

HISTORY_DIR = CACHE_DIR / "history"

# ---------------------------------------------------------------- SLF snow-depth map by date

SLF_SNOW_MAP_URL = "https://snow-maps-hs.slf.ch/public/hs/map/HS1D-v2/{day}/encoded"
SLF_SNOW_COLORSCALE_URL = "https://snow-maps-hs.slf.ch/public/hs/map/colorscale"
# Earliest day with a map (checked 2026-12-07; 2024-04-01 and earlier return 404).
SLF_SNOW_MAP_FIRST_DAY = datetime.date(2024, 4, 15)
# Used if the colour scale cannot be loaded (as published on 2026-12-07).
SLF_SNOW_COLORSCALE_FALLBACK = [
    {"color": "#CDFFCD", "start": 1},
    {"color": "#99F0B2", "start": 20},
    {"color": "#53BD9F", "start": 50},
    {"color": "#3296B4", "start": 80},
    {"color": "#0670B0", "start": 120},
    {"color": "#054F8C", "start": 200},
    {"color": "#610432", "start": 300},
    {"color": "#4D020F", "start": 400},
]
SNOW_TIMEPOINT_PREFIX = "slf-hs:"


class NoSnowMap(Exception):
    """SLF has no snow map for this day (e.g. a gap in the archive, or summer)."""


def past_snow_timepoint(day):
    """Cache key of the SLF map of `day`, used like the MeteoSwiss picture URL for today's map."""
    return f"{SNOW_TIMEPOINT_PREFIX}{day.isoformat()}"


def past_snow_day(snow_timepoint):
    """The day of an SLF map cache key, or None for today's MeteoSwiss map."""
    if isinstance(snow_timepoint, str) and snow_timepoint.startswith(SNOW_TIMEPOINT_PREFIX):
        return datetime.date.fromisoformat(snow_timepoint[len(SNOW_TIMEPOINT_PREFIX):])
    return None


@st.cache_data(show_spinner=False)
def slf_snow_colorscale():
    """[{"color", "start" (cm)}], shallow first. Saved to disk after the first download."""
    path = HISTORY_DIR / "slf_snow_colorscale.json"
    try:
        response = requests.get(SLF_SNOW_COLORSCALE_URL, headers=HTTP_HEADERS, timeout=20)
        response.raise_for_status()
        steps = response.json()["steps"]
        HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(steps), encoding="utf-8")
    except (requests.RequestException, ValueError, KeyError):
        steps = json.loads(path.read_text(encoding="utf-8")) if path.exists() else SLF_SNOW_COLORSCALE_FALLBACK
    return sorted(steps, key=lambda step: step["start"])


@st.cache_data(show_spinner="Loading the SLF snow map of that day…", max_entries=8)
def fetch_slf_snow_map(day):
    """The SLF map of `day` (a date) as {"valid_at", "extent", "class_cm"}.

    extent: Web Mercator [min x, min y, max x, max y] of the image.
    class_cm: per pixel the lower limit (cm) of its snow class, -1 where the map has no snow.
    Raises NoSnowMap if SLF has no map for that day.
    """
    folder = HISTORY_DIR / "slf_snow_map"
    image_path, meta_path = folder / f"{day}.webp", folder / f"{day}.json"
    if image_path.exists() and meta_path.exists():
        meta, image_bytes = json.loads(meta_path.read_text(encoding="utf-8")), image_path.read_bytes()
    else:
        response = requests.get(SLF_SNOW_MAP_URL.format(day=day.isoformat()), headers=HTTP_HEADERS, timeout=60)
        if response.status_code == 404:
            try:
                code = response.json().get("code", "NO_DATA")
            except ValueError:
                code = "NO_DATA"
            raise NoSnowMap(code)
        response.raise_for_status()
        meta = {
            "valid_at": response.headers["ch.slf.snow-maps.valid-at"],
            "extent": json.loads(response.headers["ch.slf.snow-maps.extent"]),
        }
        image_bytes = response.content
        folder.mkdir(parents=True, exist_ok=True)
        image_path.write_bytes(image_bytes)
        meta_path.write_text(json.dumps(meta), encoding="utf-8")

    rgb = np.asarray(Image.open(io.BytesIO(image_bytes)).convert("RGB"))
    return {"valid_at": meta["valid_at"], "extent": meta["extent"], "class_cm": decode_slf_classes(rgb)}


@st.cache_data(ttl=15 * 60, show_spinner=False)
def slf_snow_map_published(day):
    """Whether SLF has a map for `day`. A missing one is asked again after 15 minutes,
    so today's map, out each morning, appears without a request on every rerun."""
    try:
        fetch_slf_snow_map(day)
    except NoSnowMap:
        return False
    return True


def decode_slf_classes(rgb):
    """Snow class (lower limit in cm, -1 = no snow) of each pixel of an SLF "encoded" image.

    Worked out from the White Risk web app (its map shader and `getSampleAt`):
    - blue ≥ 128 means the pixel has snow data;
    - red is a position on a 256-step palette in which class i starts at
      floor((start_i − first start) / (last start − first start) · 255);
    - green is the snow-covered share of the pixel (not used here).
    """
    starts = np.array([step["start"] for step in slf_snow_colorscale()])
    palette_starts = np.floor((starts - starts[0]) / (starts[-1] - starts[0]) * 255).astype(int)
    red = rgb[..., 0].astype(float)
    palette_index = np.clip(np.floor((red / 255 + 0.5 / 256) * 256), 0, 255).astype(int)
    class_index = np.searchsorted(palette_starts, palette_index, side="right") - 1
    class_cm = starts[np.clip(class_index, 0, len(starts) - 1)]
    return np.where(rgb[..., 2] >= 128, class_cm, -1)


def slf_snow_polygons_lv03(snow_map, mask):
    """Outlines of the pixels where `mask` is True, as shapely polygons in LV03 metres.

    The outline runs half-way between pixel centres (contour at 0.5 of the 0/1 mask).
    """
    x0, y0, x1, y1 = snow_map["extent"]
    height, width = mask.shape
    pixel_w, pixel_h = (x1 - x0) / width, (y1 - y0) / height
    # Pad by one empty pixel so areas at the image edge are closed; rows are flipped so y increases.
    z = np.pad(mask[::-1].astype(float), 1)
    xs = x0 + (np.arange(-1, width + 1) + 0.5) * pixel_w
    ys = y0 + (np.arange(-1, height + 1) + 0.5) * pixel_h
    points_list, offsets_list = contour_generator(xs, ys, z, fill_type=FillType.OuterOffset).filled(0.5, 2.0)

    polygons = []
    for points, offsets in zip(points_list, offsets_list):
        lv03_x, lv03_y = WEB_MERCATOR_TO_LV03.transform(points[:, 0], points[:, 1])
        rings = [
            np.column_stack([lv03_x[start:end], lv03_y[start:end]])
            for start, end in zip(offsets[:-1], offsets[1:])
            if end - start >= 4
        ]
        if rings:
            polygons.append(shapely.make_valid(shapely.Polygon(rings[0], rings[1:])))
    return polygons


def slf_snow_bounds_wgs84(snow_map):
    """[[south, west], [north, east]] of the image, for a Leaflet image overlay."""
    x0, y0, x1, y1 = snow_map["extent"]
    (west, east), (south, north) = WEB_MERCATOR_TO_WGS84.transform([x0, x1], [y0, y1])
    return [[south, west], [north, east]]


# ---------------------------------------------------------------- station measurements of a day

SLF_HISTORY_FILES = {
    # network label: (data file, station list)
    "SLF IMIS": (
        "https://measurement-data.slf.ch/imis/data/daily_snow_values/daily_snow.csv",
        "https://measurement-data.slf.ch/imis/stations.csv",
    ),
    "SLF study plot": (
        "https://measurement-data.slf.ch/study-plot/data/all-stations.csv",
        "https://measurement-data.slf.ch/study-plot/stations.csv",
    ),
}
METEOSWISS_NETWORKS = {
    # network label: (collection, snow-depth parameter)
    "MeteoSwiss automatic": ("ogd-smn", "htoautd0"),
    "MeteoSwiss manual": ("ogd-nime", "hto000d0"),
}
METEOSWISS_DATA_URL = "https://data.geo.admin.ch/ch.meteoschweiz.{collection}"
# Station history is kept from this day on (a little before the first SLF map).
HISTORY_KEEP_FROM = "2024-04-01"
# A file that did not contain the wanted day is not downloaded again within this time
# (the SLF files are rebuilt once a day around 04:05 UTC).
HISTORY_RETRY_S = 6 * 3600
STATION_COLUMNS = ["network", "code", "name", "lat", "lon", "elevation", "day", "snow_cm", "new_snow_cm"]


def _cached_table(name, needed_day, download):
    """A table from cache/history/{name}.parquet, downloaded again if it ends before `needed_day`.

    Old rows are never thrown away, so days that later drop out of a source's
    "recent" file stay available.
    """
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    path, meta_path = HISTORY_DIR / f"{name}.parquet", HISTORY_DIR / f"{name}.json"
    table = pd.read_parquet(path) if path.exists() else None
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    has_day = table is not None and (table["day"] >= needed_day.isoformat()).any()
    recently_tried = time.time() - meta.get("downloaded_at", 0) < HISTORY_RETRY_S
    if has_day or (table is not None and recently_tried):
        return table

    fresh = download()
    if table is not None:
        fresh = pd.concat([table, fresh]).drop_duplicates(["network", "code", "day"], keep="last")
    fresh = fresh.sort_values(["network", "code", "day"]).reset_index(drop=True)
    fresh.to_parquet(path, index=False)
    meta_path.write_text(json.dumps({"downloaded_at": time.time()}), encoding="utf-8")
    return fresh


def _download_slf_history():
    """Daily snow depth of all SLF IMIS stations and study plots since HISTORY_KEEP_FROM."""
    tables = []
    for network, (data_url, stations_url) in SLF_HISTORY_FILES.items():
        stations = pd.read_csv(io.StringIO(_get_text(stations_url)))
        response = requests.get(data_url, headers=HTTP_HEADERS, timeout=600)
        response.raise_for_status()
        data = pd.read_csv(io.BytesIO(response.content), usecols=["station_code", "measure_date", "HS", "HN_1D"])
        data["day"] = data["measure_date"].str[:10]
        data = data[(data["day"] >= HISTORY_KEEP_FROM) & data["HS"].notna()]
        data = data.merge(stations, on="station_code")
        tables.append(pd.DataFrame({
            "network": network,
            "code": data["station_code"],
            "name": data["label"],
            "lat": data["lat"],
            "lon": data["lon"],
            "elevation": data["elevation"],
            "day": data["day"],
            "snow_cm": data["HS"],
            "new_snow_cm": data["HN_1D"],
        }))
    return pd.concat(tables)[STATION_COLUMNS]


def _get_text(url, encoding="utf-8"):
    response = requests.get(url, headers=HTTP_HEADERS, timeout=60)
    response.raise_for_status()
    return response.content.decode(encoding)


def _meteoswiss_snow_stations(collection, parameter, year):
    """Stations of one MeteoSwiss network that measured snow depth in `year`, as a DataFrame."""
    base = METEOSWISS_DATA_URL.format(collection=collection)
    inventory = pd.read_csv(io.StringIO(_get_text(f"{base}/{collection}_meta_datainventory.csv", "latin-1")), sep=";")
    inventory = inventory[inventory["parameter_shortname"] == parameter]
    until = pd.to_datetime(inventory["data_till"], format="%d.%m.%Y %H:%M", errors="coerce")
    inventory = inventory[until.isna() | (until.dt.year >= year)]
    stations = pd.read_csv(io.StringIO(_get_text(f"{base}/{collection}_meta_stations.csv", "latin-1")), sep=";")
    return stations[stations["station_abbr"].isin(inventory["station_abbr"])]


def _meteoswiss_daily_csv(collection, abbr, year):
    """Daily CSV text covering `year` for one station.

    The current year is in the "_d_recent" file. Earlier years are at the end of the long
    "_d_historical" file; only its end is downloaded (HTTP range), enlarged until it
    reaches 1 January of that year.
    """
    abbr = abbr.lower()
    base = f"{METEOSWISS_DATA_URL.format(collection=collection)}/{abbr}/{collection}_{abbr}_d_"
    if year >= datetime.date.today().year:
        return _get_text(base + "recent.csv", "latin-1")

    url = base + "historical.csv"
    header = requests.get(url, headers={**HTTP_HEADERS, "Range": "bytes=0-4095"}, timeout=60)
    header.raise_for_status()
    header_line = header.content.decode("latin-1").splitlines()[0]
    size = 256_000 * (datetime.date.today().year - year)
    while True:
        response = requests.get(url, headers={**HTTP_HEADERS, "Range": f"bytes=-{size}"}, timeout=120)
        response.raise_for_status()
        text = response.content.decode("latin-1")
        if response.status_code == 200:  # the server sent the whole file
            return text
        lines = text.splitlines()[1:]  # the first line is usually cut off
        first_day = lines[0].split(";")[1] if lines else ""
        total = int(response.headers.get("Content-Range", "/0").rsplit("/", 1)[1] or 0)
        if not lines or first_day[6:10] < str(year) or size >= total:
            return header_line + "\n" + "\n".join(lines)
        size *= 2


def _download_meteoswiss_history(year):
    """Daily snow depth of all MeteoSwiss automatic and manual snow stations in `year`."""
    tables = []
    for network, (collection, parameter) in METEOSWISS_NETWORKS.items():
        stations = _meteoswiss_snow_stations(collection, parameter, year)

        def station_rows(station):
            try:
                text = _meteoswiss_daily_csv(collection, station["station_abbr"], year)
            except requests.RequestException:
                return None
            data = pd.read_csv(io.StringIO(text), sep=";", usecols=lambda c: c in ("reference_timestamp", parameter))
            if parameter not in data:
                return None
            day = pd.to_datetime(data["reference_timestamp"], format="%d.%m.%Y %H:%M", errors="coerce")
            data = data.assign(day=day.dt.strftime("%Y-%m-%d"))
            data = data[(day.dt.year == year) & pd.to_numeric(data[parameter], errors="coerce").notna()]
            return pd.DataFrame({
                "network": network,
                "code": station["station_abbr"],
                "name": station["station_name"],
                "lat": station["station_coordinates_wgs84_lat"],
                "lon": station["station_coordinates_wgs84_lon"],
                "elevation": station["station_height_masl"],
                "day": data["day"],
                "snow_cm": pd.to_numeric(data[parameter]),
                "new_snow_cm": np.nan,
            })

        with ThreadPoolExecutor(max_workers=8) as pool:
            tables += [table for table in pool.map(station_rows, [row for _, row in stations.iterrows()]) if table is not None]
    return pd.concat(tables)[STATION_COLUMNS] if tables else pd.DataFrame(columns=STATION_COLUMNS)


@st.cache_data(show_spinner=False, max_entries=8)
def stations_measured_on(day):
    """Every station with a snow-depth measurement on `day` (a date), as a list of dicts.

    The first call downloads the SLF files (about 145 MB) and the MeteoSwiss files of that
    year; afterwards they come from cache/history/. Returns (stations, failed sources).
    """
    failed = []
    tables = []
    try:
        tables.append(_cached_table("slf_stations", day, _download_slf_history))
    except (requests.RequestException, ValueError, KeyError) as error:
        failed.append(f"SLF ({error})")
    try:
        tables.append(_cached_table(f"meteoswiss_stations_{day.year}", day, lambda: _download_meteoswiss_history(day.year)))
    except (requests.RequestException, ValueError, KeyError) as error:
        failed.append(f"MeteoSwiss ({error})")
    if not tables:
        return [], failed
    table = pd.concat(tables)
    table = table[table["day"] == day.isoformat()]
    stations = table.replace({np.nan: None}).to_dict("records")
    return stations, failed


def nearest_station_on(day, lat, lon):
    """Nearest station with a measurement on `day`, as (km, station dict), or None."""
    stations, _ = stations_measured_on(day)
    best = None
    for station in stations:
        km = approximate_km(station, {"lat": lat, "lon": lon})
        if best is None or km < best[0]:
            best = (km, station)
    return best
