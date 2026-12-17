# Lichtkaart Nederland 🌌

**Where are the darkest spots in the Netherlands that you can actually reach with a telescope?**

A geospatial data pipeline that combines satellite night-light data, a light-pollution model,
OpenStreetMap and Dutch open data into a ranked map of astrophotography spots for the whole country.
Type your address and it shows the best spots within your driving time.

`Python` · `PostGIS` · `SQL` · `Docker` · `osmium` · `tippecanoe` · `PMTiles` · `MapLibre GL` · `GitHub Pages`

<!-- After the first run: add docs/screenshot.png and the GitHub Pages link here -->
<!-- ![screenshot](docs/screenshot.png) -->
**Live map:** https://michielheijenk.github.io/lichtkaart-nederland/


## Architecture

```mermaid
flowchart LR
    A[Falchi 2016<br/>GeoTIFF] --> P
    B[NASA Black Marble<br/>VNP46A4 HDF5] --> P
    C[OpenStreetMap<br/>Geofabrik PBF] --> O[osmium<br/>filter + export] --> P
    D[PDOK: CBS boundaries,<br/>Natura 2000, AHN4] --> P
    P[Python ingest<br/>rasterio · pyogrio · pyarrow] --> DB[(PostGIS<br/>in Docker)]
    DB --> S[SQL analysis<br/>grid · features · score]
    S --> E[tippecanoe<br/>PMTiles + GeoJSON]
    E --> M[MapLibre web map<br/>GitHub Pages]
```

## Method

The study area is the land area of the Netherlands, divided into **~144,000 cells of 500 m** (RD New, EPSG:28992).
The grid is generated in SQL (`generate_series` + `ST_MakeEnvelope`) over a bounding box and clipped to a land mask
(the union of the CBS municipality boundaries, which exclude the sea and the big lakes).
Rasters are resampled onto the exact same grid in Python.

**Scaling to the whole country** changed three things compared with the first, regional version:

- **OpenStreetMap from a file instead of an API.** Overpass cannot deliver every field and forest of the country.
  The Geofabrik extract is filtered with `osmium` (in Docker) and streamed in Arrow batches.
- **Land cover rasterised instead of intersected.** Intersecting ~144,000 cells with millions of OSM polygons in PostGIS
  takes hours. Burning them into a 25 m raster and averaging per 500 m cell takes minutes, with the same result
  to within a few percent.
- **Vector tiles instead of GeoJSON.** The cells would be ~60 MB as GeoJSON. As one PMTiles file (~15 MB) the browser
  fetches only the tiles in view, with HTTP range requests, still from a static host.

Per cell, four factors are scaled to 0–1 and combined into a weighted score:

| Factor | Source | Default weight |
|---|---|---|
| **Darkness**: modelled zenith sky brightness (SQM, mag/arcsec²) | Falchi et al. 2016 | 0.45 |
| **Local darkness**: few direct light sources in the cell | NASA Black Marble | 0.15 |
| **Access**: distance to the nearest public car park (KNN with `<->`) | OpenStreetMap | 0.15 |
| **Open horizon**: share of heath, grassland or farmland instead of forest | OpenStreetMap | 0.15 |

Weights live in the `score_weights` table, so they can be tuned without changing code (`make rescore`).
Distance is deliberately not part of the score: every visitor starts somewhere else.

**Candidate spots** (1000): the best cell per 3 × 3 km block (`DISTINCT ON`), one per car park.
Purely by score nearly all of them would be in Drenthe, Friesland and on the Veluwe, so every 15 × 15 km region
keeps its best two and the remaining places go to the highest scores. That way there is a decent spot within reach
from anywhere in the country.

### Horizon analysis (AHN4)

Every candidate gets a horizon analysis from the observer's point of view: the nearest public car park,
where you can usually stand at night even when the nature area is closed.

- A 0.5 m surface model (DSM: ground + trees + buildings) and terrain model (DTM) are fetched per spot from the PDOK AHN WCS.
- Observer height = DTM ground level + 1 m (a telescope on a tripod).
- For every degree of azimuth, a ray is cast up to 400 m; the steepest angle to the DSM is the horizon in that direction.
- Summary: visible share of the sky (Σ 1 − sin h) and mean horizon height to the south (135–225°).
- `top_spots_final` re-ranks the candidates with a `horizon` weight (default 0.25). The map shows a polar horizon diagram per spot.

The ray casting is pure numpy (`lichtkaart/horizon.py`) and unit-tested on synthetic terrain.

### Travel time from your own address

Visitors type an address, postcode or place in the map. The browser geocodes it with the
PDOK Locatieserver and asks the OSRM table service (hosted by FOSSGIS) for a 1 × 200 matrix in a single request:
driving time and road distance to the 150 nearest candidates plus the 50 best-scoring ones within 200 km,
so both nearby spots and the really dark ones further away are found. A slider then filters on minutes. Nothing is stored by the site and no API key is needed,
so a static page on GitHub Pages is enough. Times are free-flow (no traffic).

### Validation

The model is checked against ground truth: the nine Sky Quality Meter stations of the RIVM
*Meetnet Hemelhelderheid Nederland* (2011–2012). Measured value = median over the whole night without moonlight.

| Station | Measured (mcd/m²) | Measured SQM | Model SQM | Model − measured (mag) |
|---|---:|---:|---:|---:|
| Schiermonnikoog | 0.30 | 21.39 | 21.81 | +0.42 |
| Springendal | 0.45 | 20.95 | 21.26 | +0.31 |
| Radio Kootwijk | 0.57 | 20.69 | 20.91 | +0.21 |
| Arkemheen | 1.1 | 19.98 | 20.31 | +0.33 |
| Cabauw | 1.9 | 19.39 | 19.70 | +0.31 |
| Arnhem | 5.5 | 18.23 | 19.70 | +1.47 |
| Utrecht | 13 | 17.30 | 18.76 | +1.46 |
| Vlaardingen* | 14 | 17.22 | 17.62 | +0.40 |
| Schipluiden | 24 | 16.63 | 16.01 | −0.62 |

Correlation on a log scale over the 8 reliable stations: **r = 0.93**.

- **Rural stations** (where you would go stargazing) follow the model closely, with a constant offset:
  the model is 0.2–0.4 mag too dark. Part of that is expected: the measured medians include cloudy nights,
  and clouds reflect city light back down.
- **Urban stations** (Arnhem, Utrecht) are 1.5 mag brighter than modelled: at 500 m resolution Falchi smooths out
  the street lights right next to the meter.
- **Schipluiden** sits among greenhouses that light up after midnight; there the model is too bright.
- \*The "whole night" row for Vlaardingen in the RIVM document is identical to Utrecht's and does not fit
  Vlaardingen's own before/after-midnight values, so it is left out of the summary.

The ranking is about relative darkness, so a constant offset does not change which spots come out on top.
See `sql/06_validation.sql` and the views `validation` and `validation_summary`.

## Quickstart

Requirements: Docker, Python 3.11+, GDAL-compatible wheels (installed with pip), `make`, ~10 GB free disk.

```bash
cp .env.example .env
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Download the Falchi GeoTIFF into data/raw/ (see BOUWGIDS.md, phase 2).
# The OSM extract is downloaded automatically.

make all      # tools image, PostGIS, ingest, analyse, validate, horizon, export
make serve    # http://localhost:8000 (with range requests, needed for PMTiles)
```

Individual steps: `make up`, `make tools`, `make init`, `make ingest`, `make sql`, `make validate`, `make horizon`, `make export`, `make test`.
The first horizon run downloads ~3 GB of AHN cut-outs and takes a few hours; after that it is cached.

## Repository layout

```
lichtkaart/      shared code: config + grid convention, DB helpers, raster helpers, units
ingest/          one script per data source
sql/             analysis, numbered and idempotent
analysis/        horizon analysis (AHN4) and place names
export/          PostGIS -> PMTiles + GeoJSON, and a local server with range requests
map/             static web map (no build step)
tools/           Dockerfile with osmium and tippecanoe
tests/           grid convention, unit conversions, horizon, names
```

## Data sources and licences

| Data | Licence |
|---|---|
| Falchi et al. (2016), *The New World Atlas of Artificial Night Sky Brightness*, GFZ Data Services, doi:10.5880/GFZ.1.4.2016.001 | CC BY-NC 4.0 |
| NASA Black Marble VNP46A4 (Román et al. 2018), LAADS DAAC | NASA open data |
| © OpenStreetMap contributors (extract by Geofabrik) | ODbL |
| CBS Wijk- en buurtkaart / gebiedsindelingen, municipality boundaries (via PDOK) | CC BY 4.0 |
| Natura 2000 (RVO, via PDOK) | Public domain |
| Actueel Hoogtebestand Nederland AHN4 (Rijkswaterstaat, via PDOK WCS) | CC0 |
| BRT Achtergrondkaart (© Kadaster, via PDOK) | see PDOK |
| RIVM Meetnet Hemelhelderheid Nederland, "Kentallen" per station (rivm.nl/mhn) | RIVM |
| PDOK Locatieserver (geocoding in the browser) | Public domain |
| OSRM routing on OpenStreetMap data, hosted by FOSSGIS (routing.openstreetmap.de) | ODbL data, fair-use service |

Raw data is not included in this repository.

## Limitations

- Falchi models 2015 light emissions; the switch to LED lighting since then is not in it.
- The OSM land cover is a proxy for an open horizon; it does not model the horizon itself.
- Many nature areas are closed at night or include quiet zones for wildlife. The map flags Natura 2000 but does not know opening hours.
- Validation uses nine stations from 2011–2012; there are no public SQM measurements on the map's own car parks yet.

## Roadmap

- [x] Horizon analysis with the AHN4 elevation model
- [x] Driving time from any address (PDOK + OSRM, client-side)
- [x] The whole country: land mask, OSM from PBF, rasterised land cover, vector tiles
- [x] Validation against all nine RIVM stations
- [ ] Search the best observing point within ~100 m of each car park
- [ ] Change map: Falchi 2015 vs. latest Black Marble year
- [ ] Night closures as a filter layer
- [ ] Better spreading with `ST_ClusterDBSCAN`
- [ ] Own measurements: sky background from Seestar S50 sessions as extra validation points

## Licence

Code: MIT. Data: see the table above.
