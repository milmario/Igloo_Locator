"""The sidebar: every setting the user can change, returned as one Settings object."""
import datetime
from dataclasses import dataclass

import requests
import streamlit as st

from iglu.config import SNOW_BANDS, TOP_ACCOMMODATION_M
from iglu.sources.avalanche import DANGER_NAMES, bulletin_validity, fetch_avalanche_bulletin
from iglu.sources.snow import fetch_meteo_snow_map, fetch_slf_snow, fetch_snow_depth


@dataclass
class Settings:
    minimum_snow: int
    max_danger: int
    radius_km: int
    require_accommodation: bool
    show_cableways: bool
    # Publication time of the loaded avalanche bulletin (its cache key), or None if not loaded.
    bulletin_key: str | None
    # Snow map: all depth classes in colour (True) or only the areas ≥ minimum in green (False).
    show_snow_classes: bool
    # Optional map overlays.
    show_snow_depth: bool
    show_slf_snow: bool
    show_slf_surface: bool
    show_winter_huts: bool
    show_slope: bool
    show_wildlife: bool
    show_avalanche: bool
    dark_basemap: bool


def render():
    with st.sidebar:
        st.header("Snow depth")
        minimum_snow = st.select_slider(
            "Minimum snow depth",
            options=SNOW_BANDS,
            value=80,
            format_func=lambda value: f"{value} cm",
        )

        show_snow_classes = st.toggle(
            "Show all snow depths",
            value=True,
            help="On: the whole MeteoSwiss snow map in its depth colours, with classes below your "
            "minimum faded (see the legend on the map). Off: only the areas with at least the "
            "minimum, in green. The filters use the same map either way.",
        )
        st.caption(
            "Strong colours meet or exceed this snow depth; faded ones are below it."
            if show_snow_classes
            else "Green areas meet or exceed this snow depth."
        )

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
        bulletin_key = show_bulletin_status()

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

    return Settings(
        minimum_snow=minimum_snow,
        max_danger=max_danger,
        radius_km=radius_km,
        require_accommodation=require_accommodation,
        show_cableways=show_cableways,
        bulletin_key=bulletin_key,
        show_snow_classes=show_snow_classes,
        show_snow_depth=show_snow_depth,
        show_slf_snow=show_slf_snow,
        show_slf_surface=show_slf_surface,
        show_winter_huts=show_winter_huts,
        show_slope=show_slope,
        show_wildlife=show_wildlife,
        show_avalanche=show_avalanche,
        dark_basemap=dark_basemap,
    )


def show_bulletin_status():
    """Load the avalanche bulletin, show when it was published, and return its key (or None)."""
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
    return bulletin_key
