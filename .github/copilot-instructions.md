# Copilot Instructions

The project instructions, decisions and current state are kept in `CLAUDE.md` at the repository root;
data sources, licences and checks in `DATA_SOURCES.md`. Follow those files.

Short version:

- Python 3.11, Streamlit, folium, `streamlit-folium`. Start with `streamlit run app.py`.
- Rules and thresholds live in `iglu/config.py`; data sources (download and cache, no rules) in `iglu/sources/`; Streamlit UI in `iglu/ui/`.
- Do not claim a data source works until it is exercised with a script or request, and document it in `DATA_SOURCES.md`.
- SAC hut data requires explicit permission and is not used.
