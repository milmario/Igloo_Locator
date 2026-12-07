# IgluDashboard

Local dashboard for finding igloo-building spots near Swiss cableway top stations.

## Run

```powershell
python -m pip install -r requirements.txt
streamlit run app.py
```

## What it does

For every cableway top station in Switzerland with enough modelled snow nearby, it lays a
250 m grid of points around the station, removes points in wildlife rest zones, near
steep terrain, with too little snow or in avalanche regions above your limit, and shows
the best remaining spot as an igloo on the map. Top stations with a place to stay get a
bed badge. Snow values are model estimates; distances are straight line.

Pick a past date in the sidebar (from 15.04.2024) to see that day instead: the SLF snow map
of that morning, what about 550 SLF and MeteoSwiss stations measured, and that day's
avalanche bulletin. The igloo search then runs on that day's snow and danger levels.
The first past date downloads about 150 MB of station history once (kept in `cache/history/`).

Click anywhere on the map (other than an igloo or station) to check that spot: each igloo-spot
filter with pass or fail and why, the slope and aspect, steep slopes above the spot, the
snow class and nearest measurement, whether the bulletin's danger applies at that elevation,
glacier, lake or forest, the nearest top stations and places to stay. Clicking a candidate
dot checks that candidate.

## Code layout

| Path | Job |
|---|---|
| `app.py` | Builds the page: sidebar → map → igloo spots → details panel |
| `iglu/config.py` | All rules and thresholds, each with its reason |
| `iglu/stations.py` | How a cableway top station is found |
| `iglu/candidates.py` | The grid around a station, the filters in order, and the score |
| `iglu/spot_check.py` | Evaluates one clicked point: the same filters plus terrain extras |
| `iglu/geo.py` | Coordinate systems and geometry helpers |
| `iglu/sources/` | One module per data source: download and cache, no rules |
| `iglu/ui/` | Streamlit sidebar, map and details panel |

Data sources, licences and checks are documented in `DATA_SOURCES.md`.
Downloaded data is cached in `cache/` (not in git).
