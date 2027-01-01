# IgluDashboard

## Goal

Build a local Switzerland-wide dashboard for identifying potential igloo-building spots. Develop incrementally: visual map and source overlays first, then cached anchor data, spot candidates, filtering, details, and walking routes.

## Decisions

- Python 3.11 (the pinned packages have no wheels for 3.13)
- Streamlit + Folium + streamlit-folium
- One local command: `streamlit run app.py`
- Primary basemap: swisstopo `ch.swisstopo.pixelkarte-farbe`
- Switzerland-wide view is the default
- Static data should be cached; snow and avalanche data should be refreshed manually
- Official swisstopo/GeoAdmin data is preferred for map, slope, elevation, cableways, accommodations, and wildlife zones
- Snow and new-snow station data are currently from MeteoSwiss and SLF/IMIS
- Past dates: SLF snow map by date (undocumented White Risk backend, licence not stated; private local use only, ask SLF before publishing), SLF measurement-data files and MeteoSwiss station files (CC BY / open data), SLF bulletin archive (`activeAt`)
- Station values and visually interpolated maps must be labeled as estimates until a verified gridded snow product is integrated
- Walking-route distances must not be treated as straight-line distances
- SAC data requires explicit permission and is not used here

## Current state

- Code layout: `app.py` only wires the page together. Rules and thresholds are in `iglu/config.py`; data sources (download + cache, no rules) in `iglu/sources/`; top-station logic in `iglu/stations.py`; grid, filters and score in `iglu/candidates.py`; Streamlit sidebar, map and details panel in `iglu/ui/`. Keep rules out of `sources/` and `ui/`.
- The sidebar provides planned filters and optional data overlays.
- Verified overlays include swisstopo cableways, winter accommodations, slope over 30°, wildlife rest zones, hiking trails (swisstopo) and winter hiking / snowshoe trails (ASTRA, orientation only), MeteoSwiss snow stations, and SLF/IMIS snow stations.
- A visual SLF station HeatMap exists but is not used for filtering.
- Cableway top stations come from OSM (Overpass) with swisstopo heights, restricted to Switzerland and cached in `cache/`. Only stations with qualifying snow within the radius are shown.
- Candidates use a 250 m grid around each top station: inside Switzerland, outside wildlife rest zones, no slope ≥ 30° within 50 m, snow band from the chosen snow model, SLF region danger level ≤ the sidebar limit. Ranked by a simple score.
- The map shows one igloo icon per top station at its best candidate, linked to the station by a line. Stations without a passing spot are hidden. Clicking an igloo or station opens the details panel with the full candidate list.
- Accommodation at the top station: places within 300 m of the top station (swisstopo winter accommodations plus OSM `tourism=*`), cached in `cache/accommodations.json` for 30 days. Igloos get an amber bed badge; a sidebar toggle keeps only those stations. Winter opening is not known.
- Slope and wildlife flags per station and radius are static and saved in `cache/grids/` (downloaded once); snow and avalanche checks run on each change.
- Spot check (`iglu/spot_check.py`): with the "Check a spot" switch above the map on (default off, so clicks on station markers only open their popups), any map click that is not an igloo or top station (within 50 m) evaluates that point and replaces the details panel; a red pin marks it. Marker clicks report the marker's own position, so clicking a candidate dot checks that candidate. It shows the six grid filters (pass/fail and why) and extras that are not filters yet: slope and aspect from 8 swisstopo height profiles (10 m steps, 500 m), steep terrain above the spot with a rough alpha-angle rule (`SLOPE_ABOVE_ALPHA_DEG`), which bulletin problems apply at the spot's elevation, and swissTLMRegio land cover (glacier/lake/forest, 1:200 000). Plus nearest top stations, measured snow and places within 1 km.
- Not implemented as filters: glacier and lake exclusion, slopes above a spot, aspect/elevation-specific avalanche danger (all shown in the spot check only). Also not implemented: live weather, walking routes.
- Past dates: sidebar date picker (from 2024-04-15, the first SLF map). A past date swaps the snow source for the SLF map of that day (`iglu/sources/snow_history.py`), keyed as `slf-hs:YYYY-MM-DD` in place of the MeteoSwiss picture URL, so `snow_area_index`/`snow_band_at` and all filters work unchanged. The SLF map is drawn as an image overlay; its lowest class (1–20 cm) counts as the 5 cm band (`SLF_LOWEST_CLASS_COUNTS_AS`). The avalanche filter uses that day's bulletin (`BulletinKey(day, published)`). Station dots show measured values of that day; live station overlays are disabled. Past maps and station history are kept in `cache/history/` and never refetched once they cover the day. Cableways and accommodation stay today's data.
- Snow model for today: sidebar switch "Snow model", SLF (250 m, default; the White Risk map, same code path as past dates with today's date) or MeteoSwiss (1 km). The SLF map matched station measurements more often (check in `DATA_SOURCES.md`). If today's SLF map is not out yet, yesterday's is shown. Past dates always use SLF. The choice is kept in `st.session_state["snow_model_choice"]`, because Streamlit forgets a widget's state while it is hidden.
- Snow map display: sidebar switch "Show all snow depths" (default on) draws every snow class in its own colours, as strong as the green layer, with an on-map legend; off shows only the areas ≥ minimum in green. Display only; the filters are unchanged.
- Igloo builder tab: geometry and rules in `iglu/igloo.py` (constants `IGLOO_*` in `config.py`), UI in `iglu/ui/igloo_builder.py`. Method after iglubauer.ch (Bauanleitung Iglu): each person picks a sleeping mat (`IGLOO_MATS`, in a `st.data_editor` table); mats side by side with the longest in the middle (or a star), fitting at `IGLOO_SLEEPING_HEIGHT_M` with at most `IGLOO_MAX_GAP_TO_WALL_M` to the wall; catenary or elliptical dome, height = ratio × radius; blocks laid in one or two spirals (default two, each ramp over half the circle, counter-clockwise from above), each block computed with its own mesh, cut flat where the top opening reaches `IGLOO_KEY_BLOCK_OPENING_M`, then one key block. The 3D view is three.js (from jsDelivr) in `components.html`: build slider, front/top clipping planes, hover/click block details; its view state is kept in sessionStorage across reruns. Below it, `iglu/ui/floor_plan.py` draws a to-scale SVG floor plan (shown with `st.image`, as `st.html` strips SVG; downloadable): mats with sizes, inside/outside diameters, radius at sleeping height, wall thickness at the floor, gap to the wall. The tab is an `st.fragment`, so its sliders don't rerun the map. Entrance is drawn below the sleeping surface (iglubauer.ch: 20 cm); its size is illustrative and it takes no blocks.
- streamlit-folium only uses the map's own script: CSS and HTML added to the page root are dropped. Add styles and legends with `add_style` / `add_legend` (`MapScript`) in `iglu/ui/map_view.py`, and check visual changes in the running app, not only in exported map HTML.
- The app uses a dark Streamlit theme and an optionally darkened (CSS-filtered) swisstopo base map.

## Run

```powershell
python -m pip install -r requirements.txt
streamlit run app.py
```

## Source work

Keep source verification in `DATA_SOURCES.md`. Document endpoint, authentication, update rate, licence, attribution, and working status. Do not claim a source works until it is exercised with a script or request.
