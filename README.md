# IgluDashboard

A local dashboard for finding places in Switzerland to build an igloo, near cableway top
stations. It runs on your own computer as a [Streamlit](https://streamlit.io) app and uses
public Swiss data: swisstopo maps, the SLF and MeteoSwiss snow-height models, SLF/IMIS station
measurements and the SLF avalanche bulletin.

![IgluDashboard: snow depth map of Switzerland with igloo spots](docs/screenshot.png)

> **Safety.** This is a planning aid, not a safety tool. Snow values are model estimates
> or point measurements, distances are straight lines, and the avalanche filter only uses
> the regional danger level. Always read the full [SLF avalanche bulletin](https://www.slf.ch),
> judge the terrain on site, and follow local rules and wildlife rest zones.

## What it does

- **Igloo spots.** For every cableway top station in Switzerland with enough snow nearby, it
  lays a 250 m grid of points around the station and removes points that are outside
  Switzerland, in a wildlife rest zone, within 50 m of slopes of 30° or more, below your
  minimum snow depth, or in an avalanche region above your danger limit. The best remaining
  spot is shown as an igloo, linked to its station. Stations with a place to stay within
  300 m get a bed badge.
- **Details.** Click an igloo or top station to see its station data and the full list of
  candidate spots.
- **Spot check.** Switch on *Check a spot* above the map, then click anywhere: you get every
  igloo-spot filter with pass or fail and why, slope and aspect, steep slopes above the spot,
  whether the bulletin's avalanche problems apply at that elevation, glacier/lake/forest,
  nearby top stations and places to stay. With the switch off, clicks only open popups.
- **Snow model.** Choose the SLF snow map (250 m, as on White Risk; the default) or the
  MeteoSwiss model (1 km). Both are estimates and can differ by a class or more; in a check
  against station measurements, the SLF map was closer more often.
- **Igloo builder** (second tab). List who sleeps in it and pick each person's sleeping mat
  (five common sizes), then the dome shape and the block size; it
  works out the inside diameter and height, every block of the two spirals the wall is built
  in (after the [iglubauer.ch](https://iglubauer.ch/iglubau/bauanleitung-iglu/) guide), the
  snow to cut and a rough build time. A 3D model lets you build it block by block, cut it
  open from the front or the top, and point at any block for its height, ring and lean.
  The 3D view loads three.js from jsDelivr, so it needs an internet connection.
  Below it, a to-scale floor plan shows every mat with its size, the inside and outside
  diameters, the radius at sleeping height, the wall thickness and the gap to the wall; it
  can be downloaded as SVG to check on site.
- **Past dates.** Pick a date from 15.04.2024 in the sidebar to see that day: the SLF snow
  map, what about 550 SLF and MeteoSwiss stations measured, and that day's avalanche
  bulletin. The igloo search then uses that day's snow and danger levels.
- **Overlays.** Snow stations (MeteoSwiss, SLF/IMIS), winter accommodations, slopes over 30°,
  wildlife rest zones, winter hiking and snowshoe trails, summer hiking trails, avalanche
  bulletin regions, and a dark base map.

## Requirements

- **Python 3.11.** The pinned package versions have no ready-made wheels for Python 3.13, so
  use 3.11. Get it from [python.org](https://www.python.org/downloads/) (on Windows, tick
  *Add python.exe to PATH*).
- An internet connection. No accounts or API keys are needed.
- About 200 MB of disk space for downloaded data (more if you use many past dates).

## Installation

Clone the repository (or download it as a ZIP from GitHub and unpack it):

```bash
git clone https://github.com/<your-user>/IgluDashboard.git
cd IgluDashboard
```

Create a virtual environment and install the packages.

**Windows (PowerShell):**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

If PowerShell refuses to run the activation script, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or skip activation and call
`.\.venv\Scripts\python.exe` directly.

**macOS / Linux:**

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Running

With the virtual environment active:

```bash
streamlit run app.py
```

Then open <http://localhost:8501> in your browser. Stop the app with `Ctrl+C` in the
terminal.

**The first start is slow.** The app downloads the cableway network from OpenStreetMap,
station heights, accommodation and the Swiss border, and then slope and wildlife data for
every top station with snow (a progress bar shows this). That can take several minutes.
Everything is saved in `cache/`, so later starts are fast. The first past date you pick
downloads about 150 MB of station history once.

## Using it

1. In the sidebar, set the **minimum snow depth**, the **radius** around top stations and the
   **highest acceptable avalanche danger level**.
2. Igloos on the map are the best spot per top station. Click one for details and more
   candidates.
3. To check any other place, switch on **Check a spot** and click the map.
4. Snow and avalanche data are not refreshed automatically: use **Refresh snow & avalanche
   data** in the sidebar.
5. Pick a **date** to look at a past day.

To start from scratch, stop the app and delete the `cache/` folder.

## Troubleshooting

- **"Could not download the cableways from OpenStreetMap"**: the public Overpass servers are
  busy or down. The app already tries three servers twice. Reload the page after a minute or
  two. Once downloaded, the cableways are kept in `cache/` for a week, and an older copy is
  used if a later refresh fails.
- **`No matching distribution found` during `pip install`**: you are not on Python 3.11.
  Check with `python --version` inside the virtual environment and recreate it with 3.11.
- **`streamlit` is not recognised**: the virtual environment is not active. Activate it, or
  run `python -m streamlit run app.py`.
- **Something looks stale or broken after an update**: stop the app, delete `cache/`, start
  again.

## Data sources and attribution

| Data | Provider | Licence / terms |
|---|---|---|
| Base map, slope, heights, height profiles, hiking trails, winter accommodations, land cover, border | [swisstopo](https://www.swisstopo.admin.ch) / GeoAdmin | Open government data, © swisstopo |
| Winter hiking and snowshoe trails | ASTRA / SchweizMobil (via GeoAdmin) | © ASTRA / SchweizMobil |
| Wildlife rest zones | FOEN (BAFU) / cantons (via GeoAdmin) | Open government data |
| Snow-height model and stations | [MeteoSwiss](https://www.meteoswiss.admin.ch) | MeteoSwiss open data, © MeteoSwiss |
| IMIS stations, measurement data, avalanche bulletin | [WSL Institute for Snow and Avalanche Research SLF](https://www.slf.ch) | [SLF data service](https://www.slf.ch/en/services-and-products/slf-data-service/), CC BY 4.0 |
| SLF snow maps (today and past dates) | SLF (White Risk) | Licence not stated; see below |
| Cableways and accommodation | [OpenStreetMap](https://www.openstreetmap.org/copyright) via Overpass API | ODbL, © OpenStreetMap contributors |

The SLF snow maps come from the backend of SLF's White Risk app, which is not a documented
public service and states no licence. The app downloads each day only once and keeps it in
`cache/`. Use it for personal use only, and ask SLF (data@slf.ch) before publishing or
redistributing these maps. No downloaded data is included in this repository.

Endpoints, update rates and how each source was checked are documented in
[DATA_SOURCES.md](DATA_SOURCES.md). Please keep the requests light: the app caches
everything and only refreshes snow and avalanche data when you ask it to.

## Project layout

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
| `tools/` | One-off scripts used to find data endpoints (not used by the app) |
| `.streamlit/config.toml` | Dark theme and server settings |
| `cache/` | Downloaded data, created on first run (not in git) |

## Not implemented yet

Walking routes (all distances are straight lines), live weather, glacier and lake exclusion
as filters, and aspect- or elevation-specific avalanche danger as a filter (these are shown
in the spot check only). Opening times of accommodation in winter are not known.
