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
- **Two days per station:** `period_in_days=1` returns today and yesterday for each station, with yesterday listed last (checked 2026-11-28). The app picks the newest `measure_date` per station (`latest_snow_by_station`); before that fix it showed yesterday's values.

## Gridded snow depth

- **Status:** No official Switzerland-wide gridded snow-depth raster or verified WMTS/WMS source is currently integrated.
- **Current visual fallback:** The app renders a continuous-looking HeatMap from verified SLF/IMIS daily snow-height point values.
- **Limitation:** This is a visual interpolation of station measurements, not a real gridded model and not suitable for claiming exact snow depth at a candidate location.
- **Filtering:** Do not use the HeatMap pixels as filter truth yet. A future implementation should use a verified raster/model or explicitly document an inverse-distance or elevation-aware station estimate.
- **Next verification target:** Find an official MeteoSwiss/SLF gridded snow-depth or snow water-equivalent product with raster, WMS/WMTS, API, license, update frequency, and resolution documented.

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
- **Status:** WMS endpoints are live and added as optional transparent Folium overlays. They have not yet been converted into candidate filters.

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
- **Usage:** Candidate filter "highest acceptable danger level" using each region's highest `mainValue`, ignoring elevation and aspect (conservative). Candidates outside every warning region are removed. Unrated regions pass but are labelled "not rated". Optional map overlay with SLF's fill colours.
- **Refresh:** manual only (sidebar button); the app warns when `validTime.endTime` has passed.
- **Terms:** https://www.slf.ch/en/services-and-products/slf-data-service

## Swiss national boundary

- **Endpoint:** `https://api3.geo.admin.ch/rest/services/api/MapServer/ch.swisstopo.swissboundaries3d-land-flaeche.fill/CH?geometryFormat=geojson&sr=4326`
- **Provider/licence:** swisstopo swissBOUNDARIES3D, attribution "© swisstopo"
- **Result:** Working on 2026-11-22; 1.2 MB GeoJSON MultiPolygon.
- **Usage:** Cableway top stations outside Switzerland are dropped, because the MeteoSwiss snow model only covers Switzerland. 841 of 1656 OSM cableway lines in the bounding box are entirely outside Switzerland.
- **Cache:** `cache/swiss_border.geojson`, no expiry.

## Notes

- GeoAdmin is a federal geodata distribution platform. A GeoAdmin-hosted layer may be owned and attributed to another agency, such as MeteoSwiss or the FOEN.
- The map base remains swisstopo `ch.swisstopo.pixelkarte-farbe`.
