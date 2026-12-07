"""The details panel for the selected top station, and its candidate list."""
import requests
import streamlit as st

from iglu.config import (
    SCORE_WEIGHT_CLOSENESS,
    SCORE_WEIGHT_GENTLE,
    SCORE_WEIGHT_SNOW,
    STEEP_CONTEXT_M,
    TOP_ACCOMMODATION_M,
    TOP_CANDIDATES,
)
from iglu.geo import WGS84_TO_LV95
from iglu.sources.accommodation import accommodations_at, winter_accommodations_near
from iglu.sources.avalanche import avalanche_levels_at, avalanche_region_index, danger_label
from iglu.sources.heights import height_key, lookup_heights
from iglu.sources.snow import nearest_slf_station, snow_band_at, snow_map_label
from iglu.sources.snow_history import nearest_station_on


def map_geo_admin_link(lat, lon):
    easting, northing = WGS84_TO_LV95.transform(lon, lat)
    return (
        f"https://map.geo.admin.ch/#/map?lang=de&center={easting:.0f},{northing:.0f}"
        f"&z=8&bgLayer=ch.swisstopo.pixelkarte-farbe&crosshair=marker"
    )


def render_station_details(
    station, is_match, snow_timepoint, minimum_snow, radius_km, bulletin_key, accommodation_key,
    snow_date=None,
):
    st.subheader(station["name"])
    if not is_match:
        st.warning(f"Does not meet the current filter (≥ {minimum_snow} cm within {radius_km} km).")

    top, bottom = station["elevation"], station["bottom_elevation"]
    col_top, col_bottom = st.columns(2)
    col_top.metric("Top station", f"{top:.0f} m")
    col_bottom.metric("Bottom station", f"{bottom:.0f} m", f"+{top - bottom:.0f} m", delta_color="off")
    st.caption("Elevations: swisstopo terrain height at the mapped station point.")

    st.markdown(f"**Accommodation at the top station** (≤ {TOP_ACCOMMODATION_M} m, straight line)")
    if accommodation_key is None:
        st.write("Accommodation data not loaded.")
    else:
        beds = accommodations_at(accommodation_key, station["lat"], station["lon"])
        if beds:
            for item in beds:
                name = f"[{item['name']}]({item['website']})" if item.get("website") else item["name"]
                st.write(f"- 🛏 {name}, {item['kind'].lower()}, {item['distance_m']:.0f} m · {item['source']}")
        else:
            st.write("None found.")
        st.caption("From swisstopo winter accommodations and OpenStreetMap. Winter opening and free beds are not known; check before you go.")

    st.markdown(f"**Snow ({snow_map_label(snow_timepoint)})**")
    if snow_timepoint is None:
        st.write("Snow map unavailable.")
    else:
        band = snow_band_at(snow_timepoint, station["lat"], station["lon"])
        if band is None:
            st.write("At the station: no snow on the map")
        else:
            lower, upper = band
            st.write(f"At the station: {lower}–{upper} cm" if upper else f"At the station: ≥ {lower} cm")
        if "snow_distance_m" in station:
            distance_m = station["snow_distance_m"]
            st.write(
                f"Nearest area with ≥ {minimum_snow} cm: "
                + ("at the station" if distance_m == 0 else f"{distance_m / 1000:.1f} km (straight line)")
            )

    st.markdown("**Avalanche bulletin (SLF)**")
    if bulletin_key is None:
        st.write("Bulletin not loaded.")
    else:
        levels, region_of = avalanche_levels_at(bulletin_key, [station["lat"]], [station["lon"]])
        regions = avalanche_region_index(bulletin_key)[1]
        if region_of[0] < 0:
            st.write("No warning region at this point.")
        else:
            region = regions[region_of[0]]
            st.write(f"{region['names']}: **{danger_label(region['level'], region['subdivision'])}**")
            for problem in region["problems"]:
                st.caption(f"• {problem}")
        if bulletin_key.day:
            st.link_button(
                "Bulletin archive on slf.ch",
                "https://www.slf.ch/en/avalanche-bulletin-and-snow-situation/archive/",
            )
        else:
            st.link_button(
                "Full bulletin on slf.ch",
                "https://www.slf.ch/en/avalanche-bulletin-and-snow-situation/",
            )

    if snow_date is not None:
        render_nearest_station_on(snow_date, station)
    else:
        render_nearest_slf_station(station)

    render_area_accommodations(station, radius_km)


def render_nearest_station_on(day, station):
    st.markdown(f"**Nearest measured snow on {day:%d.%m.%Y}** (station)")
    try:
        nearest = nearest_station_on(day, station["lat"], station["lon"])
    except (requests.RequestException, ValueError, OSError) as error:
        nearest = None
        st.write(f"Could not load station measurements: {error}")
    if nearest is None:
        st.write("No station measurement for that day.")
        return
    km, measured = nearest
    elevation = f"{measured['elevation']:.0f} m" if measured.get("elevation") is not None else "? m"
    new_snow = measured.get("new_snow_cm")
    st.write(
        f"{measured['name']}, {elevation}, {km:.1f} km away: **{measured['snow_cm']:.0f} cm**"
        + (f", new snow 1 day {new_snow:.0f} cm" if new_snow is not None else "")
    )
    st.caption(f"{measured['network']}. A point value, not the snow at this station.")


def render_nearest_slf_station(station):
    st.markdown("**Nearest measured snow (SLF/IMIS station)**")
    try:
        nearest = nearest_slf_station(station["lat"], station["lon"])
    except (requests.RequestException, ValueError) as error:
        nearest = None
        st.write(f"Could not load SLF stations: {error}")
    if nearest:
        km, slf_station, measurement = nearest
        new_snow = measurement.get("HN_1D")
        slf_elevation = slf_station.get("elevation")
        slf_elevation_text = f"{slf_elevation:.0f} m" if isinstance(slf_elevation, (int, float)) else "? m"
        st.write(
            f"{slf_station.get('label', slf_station.get('code'))}, {slf_elevation_text}, "
            f"{km:.1f} km away: **{measurement['HS']:.0f} cm**"
            + (f", new snow 1 day {new_snow:.0f} cm" if isinstance(new_snow, (int, float)) else "")
        )
        measured = str(measurement.get("measure_date", "?"))[:10]
        st.caption(f"Measured {measured}. A point value, not the snow at this station.")


def render_area_accommodations(station, radius_km):
    st.markdown(f"**Winter accommodations within {radius_km} km** (straight line)")
    try:
        accommodations, truncated = winter_accommodations_near(station["lat"], station["lon"], radius_km)
    except (requests.RequestException, ValueError, KeyError) as error:
        accommodations, truncated = [], False
        st.write(f"Could not load accommodations: {error}")
    if accommodations:
        heights = lookup_heights([(item["lat"], item["lon"]) for item in accommodations])
        for item in accommodations[:10]:
            height = heights.get(height_key(item["lat"], item["lon"]))
            height_text = f", {height:.0f} m" if height is not None else ""
            st.write(f"- {item['name']}{height_text}, {item['distance_m'] / 1000:.1f} km")
        if len(accommodations) > 10:
            st.caption(f"…and {len(accommodations) - 10} more.")
        if truncated:
            st.caption("The swisstopo service returned its 200-result maximum; the list may be incomplete.")
    else:
        st.write("None in this radius.")

    st.link_button("Open in map.geo.admin.ch", map_geo_admin_link(station["lat"], station["lon"]))


def render_candidates(station, candidate_result):
    st.divider()
    st.markdown("**Igloo spot candidates**")
    if candidate_result is None:
        st.write("Not available (snow map or a filter source could not be loaded).")
        return

    candidates, funnel, notes = candidate_result
    for label, count in funnel:
        st.caption(f"{label}: **{count}**")
    for note in notes:
        st.warning(note)

    if not candidates:
        st.info(
            "No grid point passes all filters. The list above shows which filter removed them; "
            "try a larger radius, a lower snow depth or, with care, a higher danger level."
        )
        return

    top = candidates[:TOP_CANDIDATES]
    heights = lookup_heights([(item["lat"], item["lon"]) for item in top])
    rows = []
    for rank, item in enumerate(top, start=1):
        height = heights.get(height_key(item["lat"], item["lon"]))
        rows.append({
            "#": rank,
            "Score": round(item["score"]),
            "Dist. km": round(item["distance_m"] / 1000, 1),
            "Elev. m": round(height) if height is not None else None,
            "Δ to top m": round(height - station["elevation"]) if height is not None else None,
            "Snow": item["snow_band"],
            "Avalanche": item["danger"],
            f"Steep ≤{STEEP_CONTEXT_M} m": f"{item['steep_share']:.0%}",
        })
    st.dataframe(rows, hide_index=True, use_container_width=True)
    st.caption(
        f"Score: {SCORE_WEIGHT_CLOSENESS * 100:.0f} % closeness to the station, "
        f"{SCORE_WEIGHT_SNOW * 100:.0f} % snow above your minimum, "
        f"{SCORE_WEIGHT_GENTLE * 100:.0f} % little steep terrain within {STEEP_CONTEXT_M} m. "
        "Distances are straight line, not walking. "
        "Snow is a model estimate. Avalanche danger is the region's highest level; slopes above "
        "a spot are not checked. Glaciers and frozen lakes are not checked yet."
    )

    choice = st.selectbox(
        "Open a candidate in map.geo.admin.ch",
        options=range(len(top)),
        format_func=lambda index: f"#{index + 1} · {top[index]['distance_m'] / 1000:.1f} km · {top[index]['snow_band']}",
    )
    st.link_button("Open candidate", map_geo_admin_link(top[choice]["lat"], top[choice]["lon"]))
