"""IgluDashboard: run with `streamlit run app.py`.

This file only wires the pieces together, in the order the page is built:

1. Sidebar settings                              iglu/ui/sidebar.py
2. Map: base map, optional overlays, snow areas  iglu/ui/map_view.py
3. Igloo spots (find_igloo_spots below):
   cableway top stations                         iglu/stations.py
   → stations with enough snow within the radius iglu/stations.py
   → best candidate spot per station             iglu/candidates.py
   → accommodation at the top station            iglu/sources/accommodation.py
4. Selected station: candidate markers on the map and the details panel
                                                 iglu/ui/details.py
5. Spot check: with "Check a spot" switched on, any other click on the map
   is evaluated point by point                   iglu/spot_check.py
6. Igloo builder tab: igloo size and snow blocks iglu/igloo.py, iglu/ui/igloo_builder.py

The rules and thresholds are in iglu/config.py.
"""
import time
from dataclasses import dataclass, field

import requests
import streamlit as st

from iglu.candidates import best_spots, download_static_filters, generate_candidates, missing_static_filters
from iglu.config import TOP_ACCOMMODATION_M
from iglu.sources.accommodation import accommodations_at, fetch_accommodations
from iglu.sources.avalanche import DANGER_NAMES
from iglu.sources.overpass import OverpassError
from iglu.sources.cableways import CABLEWAY_CACHE_MAX_AGE, fetch_cableway_network
from iglu.spot_check import check_spot
from iglu.stations import find_top_stations, relevant_top_stations
from iglu.ui import igloo_builder, map_view, sidebar
from iglu.ui.details import render_candidates, render_spot_check, render_station_details

st.set_page_config(page_title="IgluDashboard", layout="wide")


@dataclass
class IglooSpots:
    """What find_igloo_spots found. Station keys are (lat, lon) of the top station."""
    top_stations: list = field(default_factory=list)  # every top station in Switzerland
    matches: list = field(default_factory=list)       # top stations with enough snow within the radius
    spots: dict = field(default_factory=dict)         # station key → best candidate (the igloo)
    top_accommodation: dict = field(default_factory=dict)  # station key → places to stay at the top
    accommodation_key: float | None = None            # accommodation data version, None if not loaded


def find_igloo_spots(settings, snow_timepoint, result):
    """Step 3 of the page. Fills `result` step by step and shows status messages.

    If a step fails, what was found before it is kept in `result`.
    """
    _, _, cableways_fetched_at = fetch_cableway_network()
    cableway_age_days = (time.time() - cableways_fetched_at) / 86400
    if cableway_age_days > CABLEWAY_CACHE_MAX_AGE / 86400:
        st.warning(
            f"Overpass unavailable — showing saved cableway data "
            f"from {cableway_age_days:.0f} days ago."
        )
    result.top_stations = find_top_stations(cableways_fetched_at)

    if snow_timepoint is None:
        st.info("Snow map unavailable, so no cableways can be checked against it.")
        result.matches = []
    else:
        result.matches = relevant_top_stations(
            result.top_stations, snow_timepoint, settings.minimum_snow, settings.radius_km
        )

    if result.matches:
        failed = download_static_filters_with_progress(result.matches, settings.radius_km)
        if failed:
            st.warning(
                f"Slope or wildlife data could not be downloaded for {failed} stations; "
                "they are skipped for now. Reload the page to retry."
            )
        result.spots = best_spots(
            tuple(sorted((station["lat"], station["lon"]) for station in result.matches)),
            settings.radius_km, settings.minimum_snow, snow_timepoint, settings.max_danger,
            settings.bulletin_key,
        )

    result.accommodation_key = load_accommodations()
    if result.accommodation_key is not None:
        result.top_accommodation = {
            key: accommodations_at(result.accommodation_key, key[0], key[1]) for key in result.spots
        }
    with_bed = sum(1 for found in result.top_accommodation.values() if found)
    if settings.require_accommodation and result.accommodation_key is not None:
        result.spots = {key: spot for key, spot in result.spots.items() if result.top_accommodation.get(key)}

    if snow_timepoint is not None:
        bed_text = (
            f" {with_bed} have accommodation at the top station (≤ {TOP_ACCOMMODATION_M} m)."
            if result.accommodation_key is not None else ""
        )
        on_day = f" on {settings.snow_date:%d.%m.%Y}" if settings.snow_date else ""
        st.caption(
            f"**{len(result.spots)} igloo spots{on_day}**, one per top station where a spot passes every filter."
            f"{' Showing only those with accommodation at the top station.' if settings.require_accommodation else bed_text} "
            f"{len(result.matches)} of {len(result.top_stations)} top stations have ≥ {settings.minimum_snow} cm snow "
            f"within {settings.radius_km} km. Distances are straight line, not walking distance."
        )

    if result.matches and not result.spots:
        st.info(
            f"No spot passes every filter at avalanche danger ≤ {settings.max_danger} "
            f"{DANGER_NAMES[settings.max_danger]}. Check the bulletin regions overlay; you can raise the "
            "acceptable danger level, with care, or lower the snow depth."
        )


def download_static_filters_with_progress(stations, radius_km):
    """One-time download of slope and wildlife data, with a progress bar. Returns the failure count."""
    missing = missing_static_filters(stations, radius_km)
    if not missing:
        return 0
    progress = st.progress(0.0, text=f"Downloading slope and wildlife data for {len(missing)} stations (one time)…")
    failed = download_static_filters(
        missing,
        radius_km,
        on_progress=lambda done, total: progress.progress(
            done / total, text=f"Slope and wildlife data: {done}/{total} stations"
        ),
    )
    progress.empty()
    return failed


def load_accommodations():
    """Load accommodation data and return its version key, or None if nothing could be loaded."""
    try:
        items, accommodation_key, failed_sources = fetch_accommodations()
        if failed_sources:
            st.warning(
                "Accommodation data could not be loaded from " + " and ".join(failed_sources)
                + "; the accommodation check may miss places. Restart the app to retry."
            )
        return accommodation_key if items else None
    except (requests.RequestException, ValueError, KeyError) as error:
        st.warning(f"Could not load accommodation data: {error}")
        return None


# ---------------------------------------------------------------- the page

st.title("IgluDashboard")

# 1. Sidebar settings.
settings = sidebar.render()

map_tab, builder_tab = st.tabs(["Map", "Igloo builder"])

with builder_tab:
    # 6. Igloo builder: size and blocks for a group (independent of the map).
    igloo_builder.render(settings.minimum_snow)

with map_tab:
    map_column, detail_column = st.columns([3, 1.2], gap="medium")
    igloos = IglooSpots()
    snow_timepoint = None
    match_by_key = {}
    selected_key = None
    selected = None
    candidate_result = None

    with map_column:
        # 2. Map with overlays and the snow areas.
        m = map_view.base_map(settings.dark_basemap)
        snow_timepoint = map_view.add_snow_areas(
            m, settings.minimum_snow, settings.show_snow_classes, settings.snow_date, settings.snow_model
        )
        # After the snow areas, so station dots are drawn on top of them.
        map_view.add_optional_overlays(m, settings)

        # 3. Igloo spots.
        if settings.show_cableways:
            try:
                find_igloo_spots(settings, snow_timepoint, igloos)
                map_view.add_igloo_spots(
                    m, igloos.matches, igloos.spots, igloos.top_accommodation,
                    igloos.accommodation_key, settings.radius_km,
                )
            except OverpassError as error:
                st.error(
                    "Could not download the cableways from OpenStreetMap. The public Overpass servers "
                    "are sometimes busy: reload the page in a minute or two. Once downloaded, the "
                    f"cableways are kept in `cache/` and this is not needed again.\n\n{error}"
                )
            except (requests.RequestException, ValueError, KeyError) as error:
                st.error(f"Could not refresh cableway network: {error}")

        map_view.finish_map(m)

        # Spot check mode. Switching it does not change the map, so zoom and position stay.
        check_mode = st.toggle(
            "Check a spot",
            key="spot_check_mode",
            help="When on, clicking the map checks that spot as an igloo site. "
            "When off, clicks only open popups; igloos and top stations still open their details.",
        )
        # Always one caption, so the map keeps its place on the page and is not rebuilt.
        st.caption(
            "Click anywhere on the map to check that spot."
            if check_mode else "Map clicks open popups only. Switch on to check a spot."
        )

        # 4. The selected station (set by a click on the map) and its candidates.
        selected_key = st.session_state.get("selected_station")
        match_by_key = {(station["lat"], station["lon"]): station for station in igloos.matches}
        top_by_key = {(station["lat"], station["lon"]): station for station in igloos.top_stations}
        selected = match_by_key.get(selected_key) or top_by_key.get(selected_key)

        if selected is not None and snow_timepoint is not None:
            try:
                candidate_result = generate_candidates(
                    selected["lat"], selected["lon"], settings.radius_km, settings.minimum_snow,
                    snow_timepoint, settings.max_danger, settings.bulletin_key,
                )
            except (requests.RequestException, ValueError, KeyError, OSError) as error:
                st.error(f"Could not generate candidates: {error}")

        # The igloo icon already marks the best candidate, so #1 is not drawn again.
        layer = map_view.candidate_layer(candidate_result, skip_best=selected_key in igloos.spots)
        selected_point = st.session_state.get("selected_point")
        map_view.add_spot_marker(layer, selected_point)
        map_state = map_view.show_map(m, layer)

        # 5. A click on an igloo or station selects it; in check mode any other click checks that point.
        click = map_view.map_click(map_state, igloos.spots, igloos.top_stations)
        if click is not None and (click[0] == "station" or check_mode):
            kind, value = click
            if kind == "station":
                st.session_state["selected_station"] = value
                st.session_state.pop("selected_point", None)
            else:
                st.session_state["selected_point"] = value
            st.rerun()

    with detail_column:
        if selected_point is not None:
            try:
                spot = check_spot(
                    selected_point[0], selected_point[1], igloos.top_stations, snow_timepoint,
                    settings.minimum_snow, settings.max_danger, settings.radius_km, settings.bulletin_key,
                )
                render_spot_check(spot, snow_timepoint, settings.snow_date, igloos.accommodation_key)
            except (requests.RequestException, ValueError, KeyError, OSError) as error:
                st.error(f"Could not check this spot: {error}")
            if st.button("Close spot check"):
                del st.session_state["selected_point"]
                st.rerun()
        elif selected is None:
            st.subheader("Details")
            st.info(
                "Click an igloo or its top station to see details and more candidate spots. "
                "Switch on **Check a spot** above the map, then click anywhere to check that spot."
            )
        else:
            render_station_details(
                selected,
                is_match=selected_key in match_by_key,
                snow_timepoint=snow_timepoint,
                minimum_snow=settings.minimum_snow,
                radius_km=settings.radius_km,
                bulletin_key=settings.bulletin_key,
                accommodation_key=igloos.accommodation_key,
                snow_date=settings.snow_date,
            )
            render_candidates(selected, candidate_result)
            if st.button("Clear selection"):
                del st.session_state["selected_station"]
                st.rerun()

    st.divider()
