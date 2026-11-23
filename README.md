# IgluDashboard

Local dashboard for identifying candidate igloo-building spots in Switzerland.

## Run

```powershell
python -m pip install -r requirements.txt
streamlit run app.py
```

The first version is a map-only scaffold: it uses the swisstopo Swiss national map and exposes the planned filter controls, but it does not yet contain live data or candidate generation.

## Current scope

- Interactive swisstopo base map
- Switzerland-wide initial view
- Sidebar controls for the planned filters
- Placeholder detail panel
