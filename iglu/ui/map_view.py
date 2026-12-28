"""The Folium map: base map, optional overlays, snow areas, igloo spots and candidate markers."""
import datetime
import json

import folium
import numpy as np
import requests
import streamlit as st
from branca.element import MacroElement
from folium.plugins import HeatMap
from jinja2 import Template
from streamlit_folium import st_folium

from iglu.config import SLF_LOWEST_CLASS_COUNTS_AS, TOP_ACCOMMODATION_M, TOP_CANDIDATES
from iglu.geo import LV95_TO_WGS84, approximate_km
from iglu.sources.avalanche import avalanche_overlay_geojson
from iglu.sources.snow import (
    METEO_SNOW_MINIMUMS,
    SLF_STATION_PAGE_URL,
    SLF_STATION_SHEET_URL,
    fetch_meteo_snow_map,
    fetch_slf_snow,
    fetch_snow_depth,
    latest_snow_by_station,
    meteoswiss_snow_geojson,
)
from iglu.sources.snow_history import (
    NoSnowMap,
    fetch_slf_snow_map,
    past_snow_timepoint,
    slf_snow_map_published,
    slf_snow_bounds_wgs84,
    slf_snow_colorscale,
    stations_measured_on,
)

SWISS_BOUNDS = [[45.75, 5.95], [47.95, 10.55]]
SWISSTOPO_TILE_URL = (
    "https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.pixelkarte-farbe/"
    "default/current/3857/{z}/{x}/{y}.jpeg"
)
# A click within this distance of an igloo or station dot selects it.
CLICK_TOLERANCE_KM = 0.05

# Inline SVG igloo (snow dome, ice-block joints, dark entrance); no external image needed.
IGLOO_ICON_HTML = (
    '<svg width="30" height="24" viewBox="0 0 30 24" xmlns="http://www.w3.org/2000/svg" '
    'style="filter:drop-shadow(0 1px 2px rgba(0,0,0,.7))">'
    '<path d="M2 22 A13 13 0 0 1 28 22 Z" fill="#F8FAFC" stroke="#0C4A6E" stroke-width="1.6"/>'
    '<g stroke="#7DB9DE" stroke-width="1" fill="none">'
    '<path d="M3.4 18.5 H26.6 M5.2 14.5 H24.8 M9.4 10.5 H20.6"/>'
    '<path d="M8 18.5 V22 M22 18.5 V22 M10 14.5 V18.5 M20 14.5 V18.5 '
    'M12 10.5 V14.5 M18 10.5 V14.5"/>'
    "</g>"
    '<path d="M11.5 22 V19 A3.5 3.5 0 0 1 18.5 19 V22 Z" fill="#0C4A6E"/>'
    "</svg>"
)
# Same igloo with an amber bed badge: accommodation at the top station.
IGLOO_WITH_BED_ICON_HTML = (
    '<div style="position:relative;width:30px;height:24px">'
    + IGLOO_ICON_HTML
    + '<svg width="14" height="14" viewBox="0 0 14 14" xmlns="http://www.w3.org/2000/svg" '
    'style="position:absolute;right:-6px;top:-6px">'
    '<circle cx="7" cy="7" r="6.3" fill="#F59E0B" stroke="#0F172A" stroke-width="1.2"/>'
    '<path d="M3 4 V10 M3 8 H11 V10 M3 6.6 H5.6 M6.4 6.6 H11 V8" stroke="#0F172A" '
    'stroke-width="1.3" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    "</svg></div>"
)


class MapScript(MacroElement):
    """JavaScript that runs together with the map, with the Leaflet map available as `map`.

    streamlit-folium only takes over the map's own script, not extra HTML or CSS added to
    the page, so styles and the legend are added from here.
    """

    _template = Template(
        "{% macro script(this, kwargs) %}"
        "(function (map) { {{ this.code }} })({{ this._parent.get_name() }});"
        "{% endmacro %}"
    )

    def __init__(self, code):
        super().__init__()
        self._name = "MapScript"
        self.code = code


def add_style(m, css):
    """Add CSS to the page the map is shown in (once, even if the map is drawn again)."""
    MapScript(
        f"var id = 'style-{abs(hash(css))}';"
        "if (!document.getElementById(id)) {"
        "  var style = document.createElement('style'); style.id = id;"
        f"  style.textContent = {json.dumps(css)}; document.head.appendChild(style);"
        "}"
    ).add_to(m)


def add_legend(m, html):
    """A legend box in the bottom-right corner of the map."""
    MapScript(
        "var legend = L.control({position: 'bottomright'});"
        "legend.onAdd = function () {"
        "  var div = L.DomUtil.create('div', 'snow-legend');"
        f"  div.innerHTML = {json.dumps(html)}; return div;"
        "};"
        "legend.addTo(map);"
    ).add_to(m)


def add_attribution(m, html):
    """Add a credit to the map's attribution line (bottom right)."""
    MapScript(f"map.attributionControl.addAttribution({json.dumps(html)});").add_to(m)


def base_map(dark_basemap):
    """Switzerland-wide map on the swisstopo base map, optionally darkened with a CSS filter."""
    m = folium.Map(
        location=[46.8182, 8.2275],
        zoom_start=8,
        min_zoom=7,
        max_zoom=18,
        control_scale=True,
        prefer_canvas=True,
        tiles=None,  # no default OpenStreetMap base map; swisstopo is the only one
    )

    folium.TileLayer(
        tiles=SWISSTOPO_TILE_URL,
        name="swisstopo Swiss Map",
        # Cableways and accommodations come from OpenStreetMap (ODbL), so it is credited here.
        attr="© swisstopo · cableways and accommodation © OpenStreetMap contributors",
        max_native_zoom=18,
        overlay=False,
        className="swisstopo-basemap",
    ).add_to(m)
    if dark_basemap:
        add_style(
            m,
            ".swisstopo-basemap{filter:invert(1) hue-rotate(180deg) brightness(.85) contrast(.9) saturate(.6);}"
            ".leaflet-container{background:#0E1117;}"
            ".leaflet-control-attribution{background:rgba(14,17,23,.8)!important;color:#9CA3AF}"
            ".leaflet-control-attribution a{color:#7DD3FC}",
        )
    # Required by the SLF data terms (CC BY 4.0): a visible source reference with a link.
    add_attribution(
        m,
        'snow and avalanche data: <a href="https://www.slf.ch" target="_blank">WSL Institute for Snow '
        'and Avalanche Research SLF</a>, <a href="https://www.meteoswiss.admin.ch" target="_blank">MeteoSwiss</a>',
    )
    return m


# ---------------------------------------------------------------- optional overlays (display only)

TRAIL_PANE = "trails"

def add_optional_overlays(m, settings):
    """The overlays from the sidebar expander. They are for looking only; no filter uses them."""
    if settings.show_avalanche and settings.bulletin_key is not None:
        folium.GeoJson(
            avalanche_overlay_geojson(settings.bulletin_key),
            name="Avalanche danger (SLF)",
            style_function=lambda feature: {
                "fillColor": feature["properties"]["fill"] or "#9CA3AF",
                "color": "#111827",
                "weight": 0.5,
                "fillOpacity": 0.35 if feature["properties"]["fill"] else 0.1,
            },
            tooltip=folium.GeoJsonTooltip(fields=["names", "danger"], aliases=["Region", "Danger"]),
            interactive=True,
        ).add_to(m)

    swisstopo_attr = "© swisstopo / federal and cantonal authorities"
    schweizmobil_attr = "© ASTRA / SchweizMobil / Swiss Hiking Trail Federation"
    wms_overlays = (
        (settings.show_hiking_trails, "ch.swisstopo.swisstlm3d-wanderwege", "Hiking trails — swisstopo", swisstopo_attr),
        (settings.show_winter_trails, "ch.astra.winterwanderwege", "Winter hiking trails — ASTRA", schweizmobil_attr),
        (settings.show_snowshoe_trails, "ch.astra.schneeschuhwanderwege", "Snowshoe trails — ASTRA", schweizmobil_attr),
        (settings.show_winter_huts, "ch.swisstopo.unterkuenfte-winter", "Winter accommodations — swisstopo", swisstopo_attr),
        (settings.show_slope, "ch.swisstopo.hangneigung-ueber_30", "Slope over 30° — swisstopo", swisstopo_attr),
        (settings.show_wildlife, "ch.bafu.wrz-wildruhezonen_portal", "Wildlife rest zones — FOEN/cantons", swisstopo_attr),
    )

    trail_layers = {"ch.swisstopo.swisstlm3d-wanderwege", "ch.astra.winterwanderwege", "ch.astra.schneeschuhwanderwege"}
    if any(enabled for enabled, layer_id, _, _ in wms_overlays if layer_id in trail_layers):
        # Trails above the snow areas (overlayPane, 400) and below the markers (600), so they stay readable.
        folium.map.CustomPane(TRAIL_PANE, z_index=450, pointer_events=False).add_to(m)

    for enabled, layer_id, name, attr in wms_overlays:
        if enabled:
            extra = {"pane": TRAIL_PANE} if layer_id in trail_layers else {}
            folium.raster_layers.WmsTileLayer(
                url="https://wms.geo.admin.ch",
                name=name,
                layers=layer_id,
                fmt="image/png",
                transparent=True,
                attr=attr,
                overlay=True,
                control=True,
                **extra,
            ).add_to(m)

    if settings.show_station_history and settings.snow_date:
        add_station_history(m, settings.snow_date)
    if settings.show_snow_depth:
        add_meteoswiss_stations(m)
    if settings.show_slf_snow:
        add_slf_stations(m)
    if settings.show_slf_surface:
        add_slf_surface(m)


def add_meteoswiss_stations(m):
    try:
        snow_data = fetch_snow_depth()
        snow_layer = folium.FeatureGroup(name="Snow depth stations (MeteoSwiss)", show=True)

        for feature in snow_data.get("features", []):
            coordinates = feature.get("geometry", {}).get("coordinates")
            if not coordinates:
                continue

            lon, lat = LV95_TO_WGS84.transform(coordinates[0], coordinates[1])
            properties = feature.get("properties", {})
            station_name = properties.get("station_name", "Unknown station")
            station_id = feature.get("id", "")
            value = properties.get("value", "N/A")
            unit = properties.get("unit", "cm")
            altitude = properties.get("altitude", "N/A")
            reference_ts = properties.get("reference_ts", "N/A")

            popup = folium.Popup(
                f"<b>{station_name} ({station_id})</b><br>"
                f"Snow depth: {value} {unit}<br>"
                f"Altitude: {altitude} m<br>"
                f"Measured: {reference_ts}",
                max_width=260,
            )
            folium.CircleMarker(
                location=[lat, lon],
                radius=5,
                color="#0B7285",
                fill=True,
                fill_color="#66D9EF",
                fill_opacity=0.9,
                popup=popup,
            ).add_to(snow_layer)

        snow_layer.add_to(m)
    except (requests.RequestException, ValueError) as error:
        st.error(f"Could not refresh snow-depth data: {error}")


def add_slf_stations(m):
    try:
        stations, daily_snow = fetch_slf_snow()
        snow_by_station = latest_snow_by_station(daily_snow)
        slf_layer = folium.FeatureGroup(name="SLF/IMIS snow stations", show=True)

        for station in stations:
            station_code = station.get("code")
            measurement = snow_by_station.get(station_code)
            if not station.get("lat") or not station.get("lon"):
                continue

            snow_height = measurement.get("HS") if measurement else "N/A"
            new_snow = measurement.get("HN_1D") if measurement else "N/A"
            measured_at = measurement.get("measure_date") if measurement else "N/A"
            popup = folium.Popup(
                f"<b>{station.get('label', station_code)} ({station_code})</b><br>"
                f"Source: SLF IMIS<br>"
                f"Snow height: {snow_height} cm<br>"
                f"New snow (1 day): {new_snow} cm<br>"
                f"Altitude: {station.get('elevation', 'N/A')} m<br>"
                f"Measured/model date: {measured_at}<br>"
                f'<a href="{SLF_STATION_PAGE_URL.format(code=station_code)}" target="_blank" rel="noopener">'
                "Live values and charts (SLF White Risk)</a><br>"
                f'<a href="{SLF_STATION_SHEET_URL.format(code=station_code)}" target="_blank" rel="noopener">'
                "Station description (PDF)</a>",
                max_width=280,
            )
            folium.CircleMarker(
                location=[station["lat"], station["lon"]],
                radius=6,
                color="#7048E8",
                fill=True,
                fill_color="#9775FA",
                fill_opacity=0.9,
                popup=popup,
            ).add_to(slf_layer)

        slf_layer.add_to(m)
    except (requests.RequestException, ValueError) as error:
        st.error(f"Could not refresh SLF snow data: {error}")


STATION_NETWORK_OUTLINE = {
    "SLF IMIS": "#FFFFFF",
    "SLF study plot": "#FFFFFF",
    "MeteoSwiss automatic": "#111827",
    "MeteoSwiss manual": "#111827",
}


def add_station_history(m, day):
    """Dots for every station that measured snow on `day`, coloured by snow class (measured, not modelled)."""
    with st.spinner("Loading station measurements of that day (the first time downloads about 150 MB)…"):
        stations, failed = stations_measured_on(day)
    if failed:
        st.warning("Station measurements could not be loaded from " + " and ".join(failed) + ".")
    steps = slf_snow_colorscale()
    layer = folium.FeatureGroup(name=f"Snow measured at stations, {day:%d.%m.%Y}", show=True)
    for station in stations:
        snow_cm = station["snow_cm"]
        color = next((step["color"] for step in reversed(steps) if snow_cm >= step["start"]), "#6B7280")
        new_snow = station.get("new_snow_cm")
        elevation = f"{station['elevation']:.0f} m" if station.get("elevation") is not None else "? m"
        has_snow = snow_cm >= 1
        folium.CircleMarker(
            location=[station["lat"], station["lon"]],
            # Small, so the snow map stays visible; stations without snow are faint.
            radius=4 if has_snow else 2.5,
            color=STATION_NETWORK_OUTLINE.get(station["network"], "#FFFFFF") if has_snow else "#6B7280",
            weight=1,
            opacity=1 if has_snow else 0.6,
            fill=True,
            fill_color=color if has_snow else "#6B7280",
            fill_opacity=0.95 if has_snow else 0.5,
            tooltip=(
                f"<b>{station['name']}</b> · {elevation}<br>"
                f"Snow depth {snow_cm:.0f} cm"
                + (f", new snow {new_snow:.0f} cm" if new_snow is not None else "")
                + f"<br>{station['network']}, measured {day:%d.%m.%Y}"
            ),
        ).add_to(layer)
    layer.add_to(m)
    st.caption(
        f"{len(stations)} stations reported a snow depth on {day:%d.%m.%Y} (grey: no snow). Dots are "
        "measured values (white outline SLF, dark outline MeteoSwiss); each tells only about its own spot."
    )


def add_slf_surface(m):
    """A visual heat map of SLF station values. An estimate for looking only; not used for filtering."""
    try:
        stations, daily_snow = fetch_slf_snow()
        snow_by_station = latest_snow_by_station(daily_snow)

        heat_data = []
        for station in stations:
            measurement = snow_by_station.get(station.get("code"))
            snow_height = measurement.get("HS") if measurement else None

            if (
                station.get("lat") is not None
                and station.get("lon") is not None
                and isinstance(snow_height, (int, float))
                and snow_height >= 0
            ):
                heat_data.append([station["lat"], station["lon"], float(snow_height)])

        if heat_data:
            HeatMap(
                data=heat_data,
                name="Estimated snow-depth surface (SLF points)",
                min_opacity=0.25,
                max_val=max(val[2] for val in heat_data),
                radius=35,
                blur=25,
                gradient={
                    0.1: "#D0EBFF",
                    0.3: "#74C0FC",
                    0.5: "#4DABF7",
                    0.7: "#9775FA",
                    1.0: "#7048E8",
                },
                overlay=True,
                control=True,
            ).add_to(m)
    except Exception as e:
        st.error(f"Could not add snow depth HeatMap: {e}")


# ---------------------------------------------------------------- snow areas (used by the filters)

MINIMUM_AREA_COLOR = "#22C55E"
# Same strength for both views of the snow map.
SNOW_FILL_OPACITY = 0.58


def add_snow_areas(m, minimum_snow, show_snow_classes, snow_date=None, snow_model="slf"):
    """Draw the snow map with a legend, and return the map's cache key ("snow timepoint").

    snow_date=None: today's map of `snow_model` ("slf" or "meteoswiss").
    A past date: the SLF map of that day.

    show_snow_classes=True: every snow-depth class in the MeteoSwiss colours.
    False: only the areas with at least `minimum_snow` cm, in one green.
    Returns None if the snow map could not be loaded; then no igloo spots can be found.
    """
    if snow_date is not None:
        return add_slf_snow_areas(m, minimum_snow, show_snow_classes, snow_date)
    if snow_model == "slf":
        return add_todays_slf_snow_areas(m, minimum_snow, show_snow_classes)
    try:
        image_data, animation_data = fetch_meteo_snow_map()
        snow_geojson = meteoswiss_snow_geojson(image_data)
        picture = animation_data["map_images"][0]["pictures"][0]
        map_date = f"{picture.get('day', '?')} {picture['timepoint']}"

        if show_snow_classes:
            # Shallow classes first, so deeper ones are drawn on top.
            snow_geojson["features"].sort(key=lambda feature: feature["properties"]["minimum"])
            folium.GeoJson(
                snow_geojson,
                name="Snow depth (all classes)",
                style_function=lambda feature: {
                    "fillColor": feature["properties"]["color"],
                    "color": feature["properties"]["color"],
                    "weight": 0,
                    "fillOpacity": SNOW_FILL_OPACITY,
                },
                overlay=True,
                # Not clickable: drawn above the station markers, it would catch their clicks.
                interactive=False,
            ).add_to(m)
            legend = snow_classes_legend(snow_legend_classes(animation_data), map_date)
        else:
            snow_geojson["features"] = [
                feature
                for feature in snow_geojson["features"]
                if feature["properties"]["minimum"] >= minimum_snow
            ]
            folium.GeoJson(
                snow_geojson,
                name=f"Areas with at least {minimum_snow} cm snow",
                style_function=lambda feature: {
                    "fillColor": MINIMUM_AREA_COLOR,
                    "color": "#16A34A",
                    "weight": 0,
                    "fillOpacity": SNOW_FILL_OPACITY,
                },
                overlay=True,
                # Not clickable: drawn above the station markers, it would catch their clicks.
                interactive=False,
            ).add_to(m)
            legend = minimum_area_legend(minimum_snow, map_date)
        add_legend(m, legend)

        # Cache key for everything derived from this snow map. The image URL holds the
        # MeteoSwiss version and the date and time, so a newer map always gets a new key
        # (the time of day alone repeats every day).
        snow_timepoint = picture["url"]
        st.caption(
            f"MeteoSwiss snow height — {picture.get('day', '?')} {picture['timepoint']} "
            f"(modeled, 1 x 1 km)"
        )
        return snow_timepoint
    except (requests.RequestException, ValueError, KeyError) as error:
        st.error(f"Could not load MeteoSwiss snow-height model: {error}")
        return None


def add_todays_slf_snow_areas(m, minimum_snow, show_snow_classes):
    """Today's SLF map; early in the morning, before it is out, yesterday's."""
    today = datetime.date.today()
    try:
        published = slf_snow_map_published(today)
    except (requests.RequestException, ValueError, KeyError, OSError):
        published = True  # add_slf_snow_areas reports the error
    if not published:
        yesterday = today - datetime.timedelta(days=1)
        st.info(f"SLF has no snow map for today yet; showing the map of {yesterday:%d.%m.%Y}.")
        return add_slf_snow_areas(m, minimum_snow, show_snow_classes, yesterday)
    return add_slf_snow_areas(m, minimum_snow, show_snow_classes, today)


def add_slf_snow_areas(m, minimum_snow, show_snow_classes, day):
    """The SLF snow map of `day`, drawn as an image in its snow-class colours."""
    try:
        snow_map = fetch_slf_snow_map(day)
    except NoSnowMap as missing:
        reason = "it is outside the snow season" if str(missing) == "OUT_OF_SEASON" else "this day is missing in its archive"
        st.info(f"SLF has no snow map for {day:%d.%m.%Y} ({reason}). Try a day before or after.")
        return None
    except (requests.RequestException, ValueError, KeyError, OSError) as error:
        st.error(f"Could not load the SLF snow map of {day:%d.%m.%Y}: {error}")
        return None

    steps = slf_snow_colorscale()
    class_cm = snow_map["class_cm"]
    valid_at = datetime.datetime.fromisoformat(snow_map["valid_at"].replace("Z", "+00:00")).astimezone()
    map_date = f"{valid_at:%d.%m.%Y %H:%M}"
    rgba = np.zeros(class_cm.shape + (4,), dtype=np.uint8)
    if show_snow_classes:
        for step in steps:
            rgba[class_cm == step["start"]] = hex_rgba(step["color"])
        classes = [
            (step["start"], steps[index + 1]["start"] if index + 1 < len(steps) else None, step["color"])
            for index, step in enumerate(steps)
        ]
        legend = snow_classes_legend(classes, map_date, "SLF model, 250 m · estimate")
    else:
        # Same rule as the filters: the lowest SLF class counts as the 5 cm class.
        counted = np.where((class_cm >= 0) & (class_cm < SLF_LOWEST_CLASS_COUNTS_AS), SLF_LOWEST_CLASS_COUNTS_AS, class_cm)
        rgba[counted >= minimum_snow] = hex_rgba(MINIMUM_AREA_COLOR)
        legend = minimum_area_legend(minimum_snow, map_date, "SLF model, 250 m · estimate")
    folium.raster_layers.ImageOverlay(
        image=rgba,
        bounds=slf_snow_bounds_wgs84(snow_map),
        opacity=SNOW_FILL_OPACITY,
        name="Snow depth (all classes)" if show_snow_classes else f"Areas with at least {minimum_snow} cm snow",
        interactive=False,
        overlay=True,
    ).add_to(m)
    add_legend(m, legend)
    past = "; past date" if day < datetime.date.today() else ""
    st.caption(f"SLF snow height — {map_date} (modelled, 250 m{past})")
    return past_snow_timepoint(day)


def hex_rgba(color):
    color = color.lstrip("#")
    return [int(color[index:index + 2], 16) for index in (0, 2, 4)] + [255]


def snow_legend_classes(animation_data):
    """[(lower cm, upper cm or None, colour)], shallow first.

    Taken from the legend MeteoSwiss publishes with the map, so the colours always match
    the data; falls back to the known class colours if the legend is missing.
    """
    classes = [
        (item["min"], item.get("max"), item["color"])
        for item in animation_data.get("legend") or []
        if "min" in item and "color" in item
    ]
    if not classes:
        lowers = sorted(METEO_SNOW_MINIMUMS.items(), key=lambda pair: pair[1])
        classes = [
            (lower, lowers[index + 1][1] if index + 1 < len(lowers) else None, "#" + color.upper())
            for index, (color, lower) in enumerate(lowers)
        ]
    return sorted(classes, key=lambda item: item[0])


LEGEND_BOX_STYLE = (
    "background:rgba(14,17,23,.88);"
    "color:#E6EDF3;border:1px solid #30363D;border-radius:6px;padding:8px 10px;"
    "font:12px/1.35 sans-serif;box-shadow:0 1px 4px rgba(0,0,0,.5);pointer-events:none"
)


def legend_swatch(color, opacity):
    return (
        f'<span style="display:inline-block;width:14px;height:11px;margin-right:6px;'
        f'vertical-align:-1px;background:{color};opacity:{opacity};outline:1px solid #FFFFFF55"></span>'
    )


def snow_classes_legend(classes, map_date, source="MeteoSwiss model, 1 km · estimate"):
    rows = []
    for lower, upper, color in reversed(classes):  # deepest at the top, like a scale
        label = f"{lower}–{upper} cm" if upper else f"≥ {lower} cm"
        rows.append(f"<div>{legend_swatch(color, 1)}{label}</div>")
    return (
        f'<div style="{LEGEND_BOX_STYLE}">'
        "<b>Snow depth</b><br>"
        f'<span style="color:#8B949E">{source}<br>{map_date}</span>'
        f'<div style="margin-top:5px">{"".join(rows)}</div>'
        "</div>"
    )


def minimum_area_legend(minimum_snow, map_date, source="MeteoSwiss model, 1 km · estimate"):
    return (
        f'<div style="{LEGEND_BOX_STYLE}">'
        f"<div>{legend_swatch(MINIMUM_AREA_COLOR, 0.8)}At least {minimum_snow} cm snow</div>"
        f'<span style="color:#8B949E">{source} · {map_date}</span>'
        "</div>"
    )


# ---------------------------------------------------------------- igloo spots

def accommodation_line(beds, accommodation_key):
    """One tooltip line saying whether the top station has accommodation."""
    if accommodation_key is None:
        return "Accommodation: not checked"
    if beds:
        line = f"🛏 At the top station: {beds[0]['name']} ({beds[0]['kind'].lower()})"
        if len(beds) > 1:
            line += f" +{len(beds) - 1} more"
        return line
    return f"No accommodation within {TOP_ACCOMMODATION_M} m of the top station"


def add_igloo_spots(m, matches, spots, top_accommodation, accommodation_key, radius_km):
    """For each station with a spot: its cableways, the station dot, the igloo, and a line between them."""
    fitting = [station for station in matches if (station["lat"], station["lon"]) in spots]
    cableway_layer = folium.FeatureGroup(name="Igloo spots and their cableways", show=True)
    radius_layer = folium.FeatureGroup(name="Search radius", show=False)

    fitting_lines = [line for station in fitting for line in station["lines"]]
    if fitting_lines:
        folium.PolyLine(
            fitting_lines,
            color="#94A3B8",
            weight=2,
            opacity=0.7,
            dash_array="8 6",
        ).add_to(cableway_layer)

    for station in fitting:
        spot = spots[(station["lat"], station["lon"])]
        station_point = [station["lat"], station["lon"]]
        beds = top_accommodation.get((station["lat"], station["lon"]), [])
        bed_line = accommodation_line(beds, accommodation_key)
        spot_point = [spot["lat"], spot["lon"]]

        folium.PolyLine(
            [station_point, spot_point],
            color="#7DD3FC",
            weight=2.5,
            opacity=0.9,
        ).add_to(cableway_layer)

        folium.CircleMarker(
            location=station_point,
            radius=4,
            color="#0F172A",
            weight=1.5,
            fill=True,
            fill_color="#E2E8F0",
            fill_opacity=1,
            tooltip=f"<b>{station['name']}</b> (top station) · {station['elevation']:.0f} m<br>"
            f"{bed_line}<br><i>Click for details</i>",
        ).add_to(cableway_layer)

        folium.Marker(
            location=spot_point,
            icon=folium.DivIcon(
                html=IGLOO_WITH_BED_ICON_HTML if beds else IGLOO_ICON_HTML,
                icon_size=(30, 24),
                icon_anchor=(15, 21),
            ),
            tooltip=(
                f"<b>Igloo spot · {station['name']}</b><br>"
                f"{spot['distance_m'] / 1000:.1f} km from the top station (straight line)<br>"
                f"Snow {spot['snow_band']} (model) · avalanche {spot['danger']}<br>"
                f"{bed_line}<br>"
                f"Score {spot['score']:.0f} · <i>click for details</i>"
            ),
        ).add_to(cableway_layer)

        folium.Circle(
            location=station_point,
            radius=radius_km * 1000,
            color="#16A34A",
            fill=True,
            fill_color="#16A34A",
            fill_opacity=0.06,
            weight=1,
            interactive=False,
        ).add_to(radius_layer)

    radius_layer.add_to(m)
    cableway_layer.add_to(m)


def finish_map(m):
    folium.LayerControl(position="topright").add_to(m)
    m.fit_bounds(SWISS_BOUNDS)


# ---------------------------------------------------------------- selected station

def candidate_layer(candidate_result, skip_best):
    """Markers for the selected station's candidates: numbered for the best TOP_CANDIDATES, dots after.

    `skip_best` leaves out #1 when the igloo icon already marks it.
    """
    layer = folium.FeatureGroup(name="Igloo spot candidates")
    if not candidate_result:
        return layer
    candidates = candidate_result[0]
    for rank, candidate in enumerate(candidates, start=1):
        tooltip = (
            f"<b>#{rank}</b> · score {candidate['score']:.0f}<br>"
            f"{candidate['distance_m'] / 1000:.1f} km from station (straight line)<br>"
            f"Snow {candidate['snow_band']} (model)"
        )
        if rank == 1 and skip_best:
            continue
        if rank <= TOP_CANDIDATES:
            folium.Marker(
                location=[candidate["lat"], candidate["lon"]],
                tooltip=tooltip,
                icon=folium.DivIcon(
                    html=(
                        '<div style="background:#1D4ED8;color:#fff;border:2px solid #fff;'
                        "border-radius:50%;width:22px;height:22px;line-height:18px;"
                        'text-align:center;font:600 12px sans-serif;box-shadow:0 1px 3px #0006">'
                        f"{rank}</div>"
                    ),
                    icon_size=(22, 22),
                    icon_anchor=(11, 11),
                ),
            ).add_to(layer)
        else:
            folium.CircleMarker(
                location=[candidate["lat"], candidate["lon"]],
                radius=3,
                color="#3B82F6",
                weight=1,
                fill=True,
                fill_opacity=0.7,
                tooltip=tooltip,
            ).add_to(layer)
    return layer


def add_spot_marker(layer, spot):
    """Pin for the spot being checked (a clicked point), as (lat, lon)."""
    if spot is None:
        return
    folium.Marker(
        location=list(spot),
        tooltip="Spot check",
        icon=folium.DivIcon(
            html=(
                '<svg width="22" height="30" viewBox="0 0 22 30" xmlns="http://www.w3.org/2000/svg" '
                'style="filter:drop-shadow(0 1px 2px rgba(0,0,0,.7))">'
                '<path d="M11 29 C11 29 2 17 2 11 A9 9 0 0 1 20 11 C20 17 11 29 11 29 Z" '
                'fill="#E11D48" stroke="#fff" stroke-width="2"/>'
                '<circle cx="11" cy="11" r="3.5" fill="#fff"/></svg>'
            ),
            icon_size=(22, 30),
            icon_anchor=(11, 29),
        ),
    ).add_to(layer)


def show_map(m, extra_layer):
    """Render the map. `extra_layer` is added without reloading the map, so zoom and position stay."""
    return st_folium(
        m,
        width=None,
        height=650,
        returned_objects=["last_object_clicked", "last_clicked"],
        feature_group_to_add=extra_layer,
        key="main_map",
    )


def map_click(map_state, spots, top_stations):
    """What the user just clicked: ("station", station key), ("point", (lat, lon)) or None.

    A click on (or within CLICK_TOLERANCE_KM of) an igloo or top station selects the station.
    Any other click, on the map or on another marker, is a point to check. Marker clicks report
    the marker's own position, so clicking a candidate dot checks exactly that candidate.
    The same click reported again on a rerun returns None.
    """
    state = map_state or {}
    clicked_object, clicked_map = state.get("last_object_clicked"), state.get("last_clicked")
    previous_object, previous_map = st.session_state.get("last_click", (None, None))
    if (clicked_object, clicked_map) == (previous_object, previous_map):
        return None
    st.session_state["last_click"] = (clicked_object, clicked_map)
    # A marker click can also reach the map; the object's position is the exact one.
    clicked = clicked_object if clicked_object and clicked_object != previous_object else clicked_map
    if not clicked:
        return None
    point = {"lat": clicked["lat"], "lon": clicked["lng"]}
    click_targets = [
        ({"lat": spot["lat"], "lon": spot["lon"]}, key) for key, spot in spots.items()
    ] + [
        ({"lat": station["lat"], "lon": station["lon"]}, (station["lat"], station["lon"]))
        for station in top_stations
    ]
    if click_targets:
        target, target_key = min(click_targets, key=lambda item: approximate_km(item[0], point))
        if approximate_km(target, point) <= CLICK_TOLERANCE_KM:
            return "station", target_key
    return "point", (point["lat"], point["lon"])
