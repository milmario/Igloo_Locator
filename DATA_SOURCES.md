# Data Source Verification

## Official continuous snow depth

- **Map:** https://whiterisk.ch/en/snow/depth
- **Provider:** WSL/SLF operational snow-hydrological service (OSHD)
- **Update:** published from 1 November to 30 June, around 07:00
- **Resolution:** approximately 250 × 250 m, cartographically smoothed
- **Inputs:** ICON meteorological forecasts/reanalysis, 25 m terrain shading/slope, station assimilation
- **Coverage:** whole Switzerland
- **Status:** Verified as a public official continuous snow-depth product and embedded directly in the dashboard.
- **Methodology:** https://www.slf.ch/en/avalanche-bulletin-and-snow-situation/snow-maps/information-about-snow-depth/
- **Limitation:** Public app integration should remain an embed until a verified downloadable raster or map endpoint is approved/documented for direct filtering.
- **Integration:** The dashboard links to the official map rather than embedding it; this avoids login/CSP framing failures.
- **Direct filtering:** No public downloadable raster or tile endpoint has yet been verified for using this model directly in candidate calculations.

## Snow depth

- **Layer/API:** `ch.meteoschweiz.messwerte-schneehoehe-automatisch-10min`
- **Endpoint:** `https://data.geo.admin.ch/ch.meteoschweiz.messwerte-schneehoehe-automatisch-10min/ch.meteoschweiz.messwerte-schneehoehe-automatisch-10min_en.json`
- **Format:** GeoJSON in Swiss LV95 / EPSG:2056
- **Provider:** MeteoSwiss, distributed through data.geo.admin.ch
- **Authentication:** None
- **Update frequency:** 10 minutes
- **License:** MeteoSwiss legal basis: https://www.meteoswiss.admin.ch/about-us/legal-basis.html
- **Result:** Working on 2026-11-22. The GeoJSON contains station names, IDs, snow depth in cm, altitude, measurement timestamp, and LV95 point coordinates.
- **Usage:** Optional map overlay; refresh is manual through the Streamlit sidebar.

## SLF/IMIS snow stations

- **Provider:** WSL Institute for Snow and Avalanche Research SLF
- **Station endpoint:** `https://measurement-api.slf.ch/public/api/imis/stations`
- **Daily snow endpoint:** `https://measurement-api.slf.ch/public/api/imis/daily-snow?period_in_days=1`
- **Format:** JSON point stations in WGS84
- **Authentication:** None
- **Result:** Working on 2026-11-22.
- **Station response:** Station code, name, longitude, latitude, elevation, canton, and station type.
- **Snow response:** 264 daily records containing station code, date, snow height (`HS`), and 1-day new snow (`HN_1D`).
- **Terms:** https://www.slf.ch/en/services-and-products/slf-data-service
- **Usage:** Optional point overlay. It is not a continuous snow-depth map and is not used for estimated filtering across unmeasured locations.
- **Station pages (links in the popup only):** live values `https://whiterisk.ch/en/conditions/measurements/station/IMIS/{code}`, station sheet `https://stationdocu.slf.ch/pdf/IMIS_{code}_EN.pdf`. Checked 2026-12-13 for 15 of 207 stations: all worked. An unknown code still returns 200, with a generic page.
- **Two days per station:** `period_in_days=1` returns today and yesterday for each station, with yesterday listed last (checked 2026-11-28). The app picks the newest `measure_date` per station (`latest_snow_by_station`); before that fix it showed yesterday's values.

## Gridded snow depth

- **Status:** No official Switzerland-wide gridded snow-depth raster or verified WMTS/WMS source is currently integrated.
- **Current visual fallback:** The app renders a continuous-looking HeatMap from verified SLF/IMIS daily snow-height point values.
- **Limitation:** This is a visual interpolation of station measurements, not a real gridded model and not suitable for claiming exact snow depth at a candidate location.
- **Filtering:** Do not use the HeatMap pixels as filter truth yet. A future implementation should use a verified raster/model or explicitly document an inverse-distance or elevation-aware station estimate.
- **Next verification target:** Find an official MeteoSwiss/SLF gridded snow-depth or snow water-equivalent product with raster, WMS/WMTS, API, license, update frequency, and resolution documented.

## Past snow conditions (checked 2026-12-07)

Goal: show snow for a past date, e.g. February 2026.

- **MeteoSwiss snow-height map: no archive.** Picture URLs contain the date (`snow-height_20261207_0500.json`), but yesterday's picture, under the current or any guessed version directory, returns 404. Only today's map can be loaded.
- **KENDA-CH1 analysis grid (`ch.meteoschweiz.ogd-analysis-kenda-ch1`): last 24 hours only**, per its STAC description and temporal extent.
- **SLF measurement API: last 7 days only.** `period_in_days` accepts only 1, 3 or 7 (`/openapi.json`); date parameters are ignored.
- **MeteoSwiss station data (open government data): works.**
  - Automatic stations: `https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/{abbr}/ogd-smn_{abbr}_d_recent.csv`, parameter `htoautd0` (snow depth, 6 UTC). 75 stations active.
  - Manual stations: `ch.meteoschweiz.ogd-nime`, parameter `hto000d0`. 249 stations active.
  - Station list and data inventory: `ogd-*_meta_stations.csv`, `ogd-*_meta_datainventory.csv`. The CSV files use `;` and latin-1.
  - Example: Davos (`DAV`) February 2026: 33 cm on 1.2., 41 cm on 13.2., 87 cm on 21.2.
  - No authentication. Licence: MeteoSwiss open data, attribution "MeteoSwiss".
  - The `_d_recent` file covers the current year (from 1.1.); older years should be in `_d_historical` (by its name; not downloaded yet).
- **SLF measurement history (file download): works.** Found via the EnviDat dataset `imis-measuring-network`, which links "data older than 7 days" to `https://measurement-data.slf.ch`. Plain directory listings, no authentication, files regenerated daily around 04:05 UTC.
  - IMIS automatic stations, one daily value per station: `https://measurement-data.slf.ch/imis/data/daily_snow_values/daily_snow.csv` (54 MB, 1.2 million rows from 1992 to yesterday). Columns `station_code, measure_date, hyear, HS, HN_1D`. There is also one file per station in `daily_snow_by_station/`, and 30-minute data in `imis/data/by_station/{code}.csv`.
  - Manual study plots (read by observers each morning): `https://measurement-data.slf.ch/study-plot/data/all-stations.csv` (91 MB, from 1930). Columns `station_code, measure_date, hyear, HS, HN_1D, HNW_1D`.
  - Station lists with coordinates and elevation: `imis/stations.csv` and `study-plot/stations.csv` (columns `network, station_code, label, active, lon, lat, elevation, station_type`).
  - Checked 2026-12-07: data up to 2026-12-06. On 15.2.2026 there were 134 IMIS stations with snow depth (1258–2953 m), e.g. Engstligenalp 110 cm, and 99 study plots (230–2690 m), e.g. Weissfluhjoch 118 cm, Mürren 60 cm.
  - **Licence:** CC BY 4.0, free of charge (https://www.slf.ch/en/services-and-products/slf-data-service/). Required: a clearly visible reference to "WSL Institute for Snow and Avalanche Research SLF" with a link to www.slf.ch. The services must not be used in a way that could overload SLF infrastructure, so download the files once and cache them; don't fetch them on every page load. Some values are raw data that are not checked.
- **Used by the app** for past dates, and for today when the sidebar's snow model is SLF (the default): the SLF map below. For past dates also the SLF and MeteoSwiss station files above and the SLF bulletin archive (`https://aws.slf.ch/api/bulletin/caaml/en/geojson?activeAt=YYYY-MM-DDT12:00:00.000Z`, checked for 2024-05-01, 2025-02-15 and 2026-02-15; summer days have no danger ratings).
- **SLF snow-depth map by date: works (not documented).** Found in the White Risk web app's config (`snowMapsBackendBasePath`) and its scripts. White Risk itself only requests `current`, but the same path takes a date:
  - `https://snow-maps-hs.slf.ch/public/hs/map/HS1D-v2/{YYYY-MM-DD}/encoded` returns a WebP (1421 × 903 px). Response headers: `ch.slf.snow-maps.valid-at` (e.g. `2026-02-15T06:00:00Z`) and `ch.slf.snow-maps.extent` (Web Mercator EPSG:3857 bounds `[minx, miny, maxx, maxy]`). A date with no map returns 404 `{"code":"NO_DATA"}` (or `OUT_OF_SEASON`); a full timestamp returns 422.
  - Colour classes: `https://snow-maps-hs.slf.ch/public/hs/map/colorscale` (discrete, cm: 1, 20, 50, 80, 120, 200, 300, 400; same colours as the MeteoSwiss map).
  - Pixel encoding (from the White Risk shader and `getSampleAt`):
    - B ≥ 128 means there is data.
    - R is the snow depth as a palette index: class *i* starts at index `floor((start_i − 1) / (400 − 1) · 255)`, and the pixel's index is `floor((R/255 + 0.5/256) · 256)`.
    - G is the covered fraction; 0.1 < G/255 < 0.5 means partly covered.
  - Model: SLF operational snow-hydrological service (OSHD), 250 m, assimilating about 440 stations; smoothed for display.
  - Coverage (checked 2026-12-07): 2024-04-15 is the earliest date found (2024-04-01 and earlier: 404), with gaps (e.g. 2024-11-01: 404). All 28 days of February 2026 are available. Summer dates return 404.
  - Today's map works with today's date (checked 2026-12-28: `valid-at` 2026-12-28T06:00:00Z). Before it is out, the app shows yesterday's map and asks again after 15 minutes.
  - Comparison of both maps for today (2026-12-28), with the measured class at 133 SLF/IMIS stations with ≥ 5 cm: SLF 57 same class, 59 lower, 17 higher; MeteoSwiss 45 same, 75 lower, 13 higher. At 46.86538, 9.22755 (2251 m) MeteoSwiss gave 120–200 cm (95 m inside the class edge), SLF 80–120 cm; nearest station La Fuorcla (CMA2, 2325 m, 3.9 km) measured 88 cm.
  - Check against measurements: on 2026-02-15, 226 SLF stations: 115 in the same class, 212 (94 %) within one class, model lower at 84 and higher at 27. On 2026-12-06, 199 stations: 117 same, 196 (98 %) within one class. As with MeteoSwiss, the model is usually lower than the point measurement.
  - **Licence: not stated.** This is the internal backend of White Risk. The SLF data service (CC BY 4.0) lists measurement data, not these maps. For a private local app: download each day once, cache it, and credit SLF. Before publishing anything, ask data(at)slf.ch.
- **Other gridded archives:**
  - OSHD 250 m daily snow depth on Zenodo (doi 10.5281/zenodo.24088217, CC BY 4.0) covers water years 2016–2025 only (to September 2025), about 600 MB per year as NetCDF.
  - KENDA and the MeteoSwiss map: no archive (see above).

## Public drinking fountains

- **Result:** Not verified as a dedicated federal swisstopo/GeoAdmin layer.
- **Test:** Searched the live GeoAdmin catalog for layer names and labels containing fountain, drinking, spring, `brunnen`, `fontain`, and `trink`.
- **Result detail:** The catalog returned no dedicated public-drinking-fountain layer ID. `ch.swisstopo.vec25-einzelobjekte` is a general VECTOR25 single-object layer and was not treated as a fountain dataset.
- **Status:** Disabled in the UI rather than displaying unverified or unrelated objects.
- **Next step:** Verify a municipal/cantonal or national open-data fountain dataset before integration. Coverage and attribution must be documented first.

## Verified map overlays

- **Cableways:** `ch.swisstopo.swisstlm3d-uebrigerverkehr` via `https://wms.geo.admin.ch`, attribution swisstopo.
- **Winter accommodations:** `ch.swisstopo.unterkuenfte-winter` via `https://wms.geo.admin.ch`, attribution swisstopo.
- **Slope over 30°:** `ch.swisstopo.hangneigung-ueber_30` via `https://wms.geo.admin.ch`, attribution swisstopo.
- **Wildlife rest zones:** `ch.bafu.wrz-wildruhezonen_portal` via `https://wms.geo.admin.ch`, attribution FOEN/cantons.
- **Hiking trails (summer):** `ch.swisstopo.swisstlm3d-wanderwege` via `https://wms.geo.admin.ch`, attribution swisstopo. Mostly not maintained in winter.
- **Winter hiking trails:** `ch.astra.winterwanderwege` via `https://wms.geo.admin.ch`, data owner ASTRA (SchweizMobil selection plus cantonal signposted trails), attribution ASTRA/SchweizMobil.
- **Snowshoe trails:** `ch.astra.schneeschuhwanderwege` via `https://wms.geo.admin.ch`, data owner ASTRA, dataset as of 2026-10-31; coverage of the non-SchweizMobil trails is limited to the cantons listed in the layer abstract. No warranty for completeness or currency; on-site signposting is authoritative.
- **Trail test (2026-12-12):** GetMap in EPSG:3857 over a Bernese Oberland box returned transparent PNGs with drawn lines for all three trail layers.
- **Status:** WMS endpoints are live and added as optional transparent Folium overlays, for orientation only. They have not yet been converted into candidate filters or walking routes.

## MeteoSwiss snow-height overlay

- **App:** https://www.meteoschweiz.admin.ch/service-und-publikationen/applikationen/schnee.html#tab=snow-height-map
- **Versions endpoint:** https://www.meteoschweiz.admin.ch/product/output/snow/maps/heights/versions.json
- **Data format:** versioned JSON with Switzerland LV95 grid coordinates and encoded polygon/area shapes
- **Grid:** 1 × 1 km as stated by MeteoSwiss
- **Current result:** Working on 2026-11-22. The app discovers the current version, retrieves `animation.json`, downloads the snow-height image JSON, and decodes it into WGS84 GeoJSON polygons for a Folium overlay.
- **Provider:** MeteoSwiss, using SLF snow modeling for the snow-height product.
- **Update:** refresh when the app's manual live-snow refresh is used; version discovery is cached for one hour.
- **Usage:** Transparent colored overlay. It can be used for candidate visualization and, after explicit coordinate/color decoding rules are finalized, for filtering.
- **Recency:** `animation.json` contains exactly one picture (checked 2026-11-28: one `map_images` entry with one picture, "Messung" 28.11.2026 06:00, version `version__20261128_0456`). The app uses that picture, so it always shows the newest map MeteoSwiss publishes; it re-checks at most one hour later, or at once with the refresh button.
- **Check against measurements (2026-11-28):** model class at the location of 129 SLF/IMIS stations vs their measured snow height that day: 59 in the same class, 115 (89 %) within one class. Where they differ, the model is usually lower (59 lower, 11 higher). Largest gaps at stations with 120–190 cm measured where the model shows 50–80 cm (L'Ecreuleuse, Trubelboden, Etang de Trente Pas). This supports the decoding and placement, and shows the 1 km model is a smoothed estimate that can be well below a point measurement.

## OpenStreetMap cableways (Overpass API)

- **Endpoint:** `https://overpass-api.de/api/interpreter` (POST, form field `data`)
- **Query:** `aerialway=station` nodes and `cable_car|gondola|chair_lift|mixed_lift` ways in the Swiss bounding box, `out geom`
- **Authentication:** None, but a descriptive `User-Agent` is required. The default `python-requests` agent is rejected with HTTP 406.
- **Licence/attribution:** ODbL, "© OpenStreetMap contributors"
- **Result:** Working on 2026-11-22 with a custom User-Agent: 6436 station nodes and 1656 lines returned. Public instance can return 504 under load.
- **Mirrors tried in order:** overpass-api.de, overpass.kumi.systems, overpass.private.coffee. On 2026-11-22 all three were unreliable (502/504/timeouts).
- **Cache:** Parsed result saved to `cache/cableways.json`, refreshed after 7 days. If all mirrors fail, the saved copy is used and the app shows a staleness warning.
- **Open point:** The project prefers swisstopo for cableways; this OSM source is used because it provides station nodes and elevations for top-station detection.

## swisstopo terrain height (cableway station elevations)

- **Endpoint:** `https://api3.geo.admin.ch/rest/services/height?easting=…&northing=…&sr=2056`
- **Response:** `{"height": "<metres>"}`
- **Authentication:** None
- **Provider/licence:** swisstopo, open government data, attribution "© swisstopo"
- **Result:** Working on 2026-11-22. About 0.1 s per request sequentially; 3083 cableway end stations took about 4.5 minutes with 8 parallel requests.
- **Usage:** Elevation of every cableway end station, used to tell top from bottom. OSM `ele` is only a fallback. 4422 of 6436 OSM station nodes had no `ele` tag.
- **Cache:** `cache/station_heights.json`, keyed by coordinates; never expires (terrain does not change). Failed lookups are retried on the next build.

## swisstopo winter accommodations (details panel)

- **Endpoint:** `https://api3.geo.admin.ch/rest/services/api/MapServer/identify` with `layers=all:ch.swisstopo.unterkuenfte-winter`, an LV95 envelope around the station, `returnGeometry=true&geometryFormat=geojson`
- **Fields used:** `name` and point geometry (LV95). Hut elevation comes from the swisstopo height service.
- **Not used:** the `url_sac_*` fields link to the SAC tour portal; SAC data needs explicit permission, so they are not shown.
- **Limit:** At most 200 features per request; the app says so if the limit is hit.
- **Result:** Working on 2026-11-22 (e.g. 7 accommodations within 8 km of Matterhorn Glacier Paradise). Includes huts just across the border.
- **Cache:** per station and radius for 7 days (in memory).

## Accommodation at the top station (swisstopo + OpenStreetMap)

- **swisstopo:** the same `identify` layer as above, for all of Switzerland (envelope `2480000,1070000,2840000,1300000`), paged with `limit=200&offset=0,200,…`. Result on 2026-11-22: 503 accommodations in 3 pages. Only `name` and geometry are used (no SAC links).
- **OpenStreetMap:** Overpass (same mirrors and User-Agent as the cableways), `nwr["tourism"~"^(hotel|guest_house|hostel|motel|chalet|apartment|alpine_hut|wilderness_hut)$"]` inside the Swiss boundary area, `out center tags`. Result on 2026-11-22: 7,594 elements, about 51 s, 2.9 MB. Licence ODbL, attribution "© OpenStreetMap contributors". Fields used: `name`, `tourism`, `website`/`contact:website`.
- **Merging:** OSM places within 100 m of a swisstopo place count as the same place and are dropped (7,774 places after merging).
- **Check:** a top station "has accommodation" if any place lies within 300 m, straight line. Spot checks on 2026-11-22 matched reality: Diavolezza 44 m (Berghaus Diavolezza), Gornergrat 76 m (Kulmhotel), Säntis 75 m, Pilatus Kulm 68 m, Kleine Scheidegg 66 m; Titlis and Corvatsch have none.
- **Not known:** winter opening, free beds, prices. OSM also contains holiday apartments and unstaffed shelters; the type is shown.
- **Cache:** `cache/accommodations.json`, refreshed after 30 days; the stale copy is used if a download fails.

## Wildlife rest zones as a candidate filter

- **Endpoint:** GeoAdmin `identify` with `layers=all:ch.bafu.wrz-wildruhezonen_portal`, LV95 envelope around the selected station, GeoJSON geometry
- **Response:** (Multi)Polygons in LV95 with `wrz_name`, `schutzs_de` (legally binding / recommended), `schutzzeit` (e.g. `20.12. - 30.04.`), canton
- **Result:** Working on 2026-11-22 (26 zones within 8 km of Davos, 0.1 s).
- **Usage:** Candidate grid points inside any zone are removed, whether binding or recommended, regardless of date. At most 200 zones per request; the app warns if the limit is hit.

## Slope over 30° as a candidate filter

- **Endpoint:** `https://wms.geo.admin.ch/` GetMap, `LAYERS=ch.swisstopo.hangneigung-ueber_30`, `CRS=EPSG:2056`, PNG with transparency
- **Method:** The station box is rendered at 10 m per pixel (coarser for radii over 10 km, max 2000 px). Any non-transparent pixel is treated as slope ≥ 30°. The colours are the 30–35°, 35–40°, 40–45° and >45° classes, plus a grey (75,75,75) of unknown meaning, which is also treated as steep to be conservative.
- **Check on 2026-11-22:** Matterhorn summit and east face 100 % steep, Oeschinensee 0 %, Davos valley floor 0 %, so the image is aligned and not flipped.
- **Limitation:** This uses a rendered map image, not the slope values; it only tells ≥ 30° from < 30°.

## SLF avalanche bulletin

- **Endpoint:** `https://aws.slf.ch/api/bulletin/caaml/en/geojson` (docs: `https://aws.slf.ch/api/bulletin/caaml`)
- **Format:** GeoJSON FeatureCollection, one Polygon per warning region (WGS84), CAAML v6 properties: `regions`, `dangerRatings[].mainValue` (low … very_high) with `customData.CH.subdivision` (minus / neutral / plus), `avalancheProblems[]` with `elevation` bounds, `aspects` and `coreZoneText`, `validTime`, `publicationTime`, `fill` colour
- **Authentication:** None
- **Update:** twice daily (around 08:00 and 17:00 local) in season
- **Result:** Working on 2026-11-22: 149 regions, 119 rated (73 considerable, 42 moderate, 4 low), 30 without a rating yet.
- **Usage:** Candidate filter "highest acceptable danger level" using each region's highest `mainValue`, ignoring elevation and aspect (conservative). The spot check also lists each avalanche problem's elevation band and aspects and says whether it applies at the spot's elevation ("treeline" is taken as 2000 m). Candidates outside every warning region are removed. Unrated regions pass but are labelled "not rated". Optional map overlay with SLF's fill colours.
- **Refresh:** manual only (sidebar button); the app warns when `validTime.endTime` has passed.
- **Terms:** https://www.slf.ch/en/services-and-products/slf-data-service

## swisstopo height profiles (spot check)

- **Endpoint:** `https://api3.geo.admin.ch/rest/services/profile.json?geom={"type":"LineString","coordinates":[[E1,N1],[E2,N2]]}&sr=2056&nb_points=51&distinct_points=true`
- **Response:** list of points with `dist`, `easting`, `northing` and `alts` (`COMB`, `DTM2`, `DTM25`); `COMB` is used (2 m model where available).
- **Authentication:** None. **Licence:** swisstopo open government data, "© swisstopo".
- **Result:** Working on 2026-12-07: a 600 m line with 61 points took 0.06 s; heights at Mitteltälli (Davos) 2414–2464 m, matching the map.
- **Usage:** Spot check only. 8 profiles of 500 m from the clicked point (N, NE, …, NW) at 10 m steps: slope and aspect at the spot from the points 20 m away, and the heights of steep (≥ 30°, slope WMS above) terrain uphill. Cached 30 days in memory.

## swissTLMRegio land cover (spot check)

- **Endpoint:** GeoAdmin `identify` with `layers=all:ch.swisstopo.vec200-landcover`, `geometryType=esriGeometryPoint`, `tolerance=0` (needs `imageDisplay` and `mapExtent`)
- **Fields used:** `objval` (e.g. `Gletscher`, `See`, `Wald`, `Fels`, `Siedl`) and `objname1` (name, `N_A` if none). No result means open land.
- **Result:** Working on 2026-12-07: Konkordiaplatz → `Gletscher`, Davoser See → `See`, Mitteltälli and Pischa → no area (open land).
- **Scale:** 1:200 000, so small glaciers, lakes and forest edges can be missed. `ch.swisstopo.vec25-primaerflaechen` was tried first but returns no class attribute.
- **Usage:** Spot check extra "not on glacier, lake or in forest"; not a filter yet.

## Swiss national boundary

- **Endpoint:** `https://api3.geo.admin.ch/rest/services/api/MapServer/ch.swisstopo.swissboundaries3d-land-flaeche.fill/CH?geometryFormat=geojson&sr=4326`
- **Provider/licence:** swisstopo swissBOUNDARIES3D, attribution "© swisstopo"
- **Result:** Working on 2026-11-22; 1.2 MB GeoJSON MultiPolygon.
- **Usage:** Cableway top stations outside Switzerland are dropped, because the MeteoSwiss snow model only covers Switzerland. 841 of 1656 OSM cableway lines in the bounding box are entirely outside Switzerland.
- **Cache:** `cache/swiss_border.geojson`, no expiry.

## Notes

- GeoAdmin is a federal geodata distribution platform. A GeoAdmin-hosted layer may be owned and attributed to another agency, such as MeteoSwiss or the FOEN.
- The map base remains swisstopo `ch.swisstopo.pixelkarte-farbe`.
