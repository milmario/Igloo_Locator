"""The sidebar: every setting the user can change, returned as one Settings object."""
import datetime
from dataclasses import dataclass

import requests
import streamlit as st

from iglu.config import SNOW_BANDS, TOP_ACCOMMODATION_M
from iglu.sources.avalanche import DANGER_NAMES, BulletinKey, bulletin_validity, fetch_avalanche_bulletin
from iglu.sources.snow import fetch_meteo_snow_map, fetch_slf_snow, fetch_snow_depth
from iglu.sources.snow_history import SLF_SNOW_MAP_FIRST_DAY, slf_snow_map_published

SNOW_MODELS = {"slf": "SLF (250 m)", "meteoswiss": "MeteoSwiss (1 km)"}


@dataclass
class Settings:
    minimum_snow: int
    max_danger: int
    radius_km: float
    require_accommodation: bool
    show_cableways: bool
    # Day to show: None for today (live data), or a past date (SLF archive).
    snow_date: datetime.date | None
    # Snow map for today: "slf" or "meteoswiss". Past dates always use the SLF map.
    snow_model: str
    # The loaded avalanche bulletin (BulletinKey, also its cache key), or None if not loaded.
    bulletin_key: BulletinKey | None
    # Snow map: all depth classes in colour (True) or only the areas ≥ minimum in green (False).
    show_snow_classes: bool
    # Optional map overlays.
    show_station_history: bool  # past date: stations measured that day
    show_snow_depth: bool
    show_slf_snow: bool
    show_slf_surface: bool
    show_winter_huts: bool
    show_slope: bool
    show_wildlife: bool
    show_hiking_trails: bool
    show_winter_trails: bool
    show_snowshoe_trails: bool
    show_avalanche: bool
    dark_basemap: bool


def render():
    with st.sidebar:
        st.header("Snow depth")
        today = datetime.date.today()
        chosen_date = st.date_input(
            "Date",
            value=today,
            min_value=SLF_SNOW_MAP_FIRST_DAY,
            max_value=today,
            format="DD.MM.YYYY",
            help="Today: live data and the snow model chosen below. A past date (from "
            f"{SLF_SNOW_MAP_FIRST_DAY:%d.%m.%Y}): the SLF snow map of that morning, what stations "
            "measured that day, and that day's avalanche bulletin.",
        )
        snow_date = chosen_date if chosen_date < today else None
        model_help = (
            "Which modelled snow map the filters and the map use. SLF (250 m, as on White Risk) "
            "matched the class measured at SLF stations more often in a check on 28.12.2026; "
            "MeteoSwiss is a coarser 1 km model. Past dates always use the SLF map."
        )
        if snow_date:
            st.radio("Snow model", options=["slf"], format_func=SNOW_MODELS.get, horizontal=True,
                     disabled=True, help=model_help)
            snow_model = "slf"
        else:
            # Kept in its own session entry: Streamlit forgets a switch while it is not shown,
            # so the choice for today survives a look at a past date.
            if "snow_model" not in st.session_state:
                st.session_state["snow_model"] = st.session_state.get("snow_model_choice", "slf")
            snow_model = st.radio("Snow model", options=list(SNOW_MODELS), format_func=SNOW_MODELS.get,
                                  horizontal=True, help=model_help, key="snow_model")
            st.session_state["snow_model_choice"] = snow_model
        if snow_date:
            st.caption(
                f"Showing **{snow_date:%d.%m.%Y}**: SLF snow map (model estimate, 250 m) and that day's "
                "avalanche bulletin. Cableways and accommodation are today's data."
            )
        minimum_snow = st.select_slider(
            "Minimum snow depth",
            options=SNOW_BANDS,
            value=120,
            format_func=lambda value: f"{value} cm",
        )

        show_snow_classes = st.toggle(
            "Show all snow depths",
            value=True,
            help="On: the whole snow map in its depth colours (legend on the map). "
            "Off: only the areas with at least the minimum depth, in green. "
            "The filters use the same map either way.",
        )
        st.caption(
            "All snow depths in colour; switch off to see only the areas with at least this depth."
            if show_snow_classes
            else "Green areas meet or exceed this snow depth."
        )

        with st.expander("Additional map overlays", expanded=bool(snow_date)):
            live_only = "Live values; not available for a past date." if snow_date else None
            show_station_history = bool(snow_date) and st.toggle(
                "Stations: measured that day",
                value=True,
                help="Snow depth measured on the chosen day at SLF stations (IMIS and study plots) "
                "and MeteoSwiss stations (automatic and manual). The first time this downloads "
                "about 150 MB of station history, saved for later.",
            )
            show_snow_depth = st.toggle("MeteoSwiss stations", value=False, disabled=bool(snow_date), help=live_only) and not snow_date
            show_slf_snow = st.toggle("SLF/IMIS stations", value=False, disabled=bool(snow_date), help=live_only) and not snow_date
            show_slf_surface = st.toggle("Estimated station surface", value=False, disabled=bool(snow_date), help=live_only) and not snow_date
            show_winter_huts = st.toggle("Winter accommodations", value=False)
            show_slope = st.toggle("Slope over 30°", value=False)
            show_wildlife = st.toggle("Wildlife rest zones", value=False)
            show_winter_trails = st.toggle(
                "Winter hiking trails",
                value=False,
                help="Signposted winter hiking trails (ASTRA/SchweizMobil). For orientation only.",
            )
            show_snowshoe_trails = st.toggle(
                "Snowshoe trails",
                value=False,
                help="Signposted snowshoe trails (ASTRA/SchweizMobil). For orientation only.",
            )
            show_hiking_trails = st.toggle(
                "Hiking trails (summer)",
                value=False,
                help="swissTLM3D hiking trails. Most are not maintained or marked in winter.",
            )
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
        bulletin_key = show_bulletin_status(snow_date)

        if st.button("Refresh snow & avalanche data"):
            fetch_meteo_snow_map.clear()
            fetch_snow_depth.clear()
            fetch_slf_snow.clear()
            slf_snow_map_published.clear()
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
            min_value=0.0,
            max_value=5.0,
            value=1.0,
            step=0.25,
            format="%.2f km",
            help="Straight-line search radius around identified cableway top stations. "
            "0 km checks only the top station itself.",
        )
        # Whole radii as int ("1 km", not "1.0 km"): also keeps the saved grid file names valid.
        if radius_km.is_integer():
            radius_km = int(radius_km)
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
        snow_date=snow_date,
        snow_model=snow_model,
        bulletin_key=bulletin_key,
        show_snow_classes=show_snow_classes,
        show_station_history=show_station_history,
        show_snow_depth=show_snow_depth,
        show_slf_snow=show_slf_snow,
        show_slf_surface=show_slf_surface,
        show_winter_huts=show_winter_huts,
        show_slope=show_slope,
        show_wildlife=show_wildlife,
        show_hiking_trails=show_hiking_trails,
        show_winter_trails=show_winter_trails,
        show_snowshoe_trails=show_snowshoe_trails,
        show_avalanche=show_avalanche,
        dark_basemap=dark_basemap,
    )


def show_bulletin_status(snow_date=None):
    """Load the avalanche bulletin (today's, or the one of `snow_date`), show when it was published,
    and return its BulletinKey (or None)."""
    bulletin_key = None
    day = snow_date.isoformat() if snow_date else None
    try:
        bulletin = fetch_avalanche_bulletin(day)
        published, valid_until = bulletin_validity(bulletin)
        if published:
            bulletin_key = BulletinKey(day, published.isoformat())
            local = lambda moment: moment.astimezone().strftime("%d.%m. %H:%M")
            if snow_date:
                st.caption(f"SLF bulletin of {snow_date:%d.%m.%Y}, published {local(published)}.")
            else:
                st.caption(f"SLF bulletin published {local(published)}, valid until {local(valid_until)}.")
                if valid_until < datetime.datetime.now(datetime.timezone.utc):
                    st.warning("This bulletin has expired. Press refresh to load the current one.")
        elif snow_date:
            st.info(f"No SLF bulletin with danger levels for {snow_date:%d.%m.%Y}; avalanche danger is not checked.")
    except (requests.RequestException, ValueError, KeyError) as error:
        st.error(f"Could not load the avalanche bulletin: {error}")
    return bulletin_key
