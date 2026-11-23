# Copilot Instructions

## Project goal

IgluDashboard is a local Streamlit dashboard for finding candidate igloo-building spots across Switzerland. Build incrementally: map and UI first, then static data, then live data, filtering, and routing.

## Current implementation

- `app.py` is the only application entry point.
- The app shows an interactive Switzerland-wide folium map using the swisstopo `ch.swisstopo.pixelkarte-farbe` WMTS tile layer.
- Sidebar controls represent planned filters but do not yet filter candidates or call external APIs.
- `detail_column` is a placeholder; candidate selection and spot details are not implemented yet.
- `requirements.txt` defines runtime dependencies.
- `.streamlit/config.toml` contains local Streamlit theme/server settings.

## Stack and commands

- Python 3.11+, Streamlit, folium, and `streamlit-folium`.
- Install with `python -m pip install -r requirements.txt`.
- Start locally with `streamlit run app.py`.
- Use the configured Python 3.11 interpreter on Windows; do not assume `python` resolves to the intended environment.

## Development conventions

- Keep changes small and verifiable at each stage.
- Preserve the swisstopo base map and visible source attribution.
- Do not add live-data calls, candidate generation, or routing before a source is verified and documented.
- Cache static reusable data such as stations, huts, and exclusion zones. Refresh snow, weather, and avalanche data manually.
- OSM means OpenStreetMap, an open geospatial dataset. Use it only after source verification.
- SAC hut data requires explicit user permission because of licensing; do not incorporate it proactively.
- Walking-route distances must not be represented as straight-line distances. Route data availability will be handled separately from the visual scaffold.

## Planned source work

Source verification should produce `DATA_SOURCES.md` with endpoint, authentication, limits, license, and a working/not-working result for each source. Do not claim a source works until a small script exercises it.
