# Lichtkaart Veluwe 🌌

**Where are the darkest spots around Apeldoorn that you can actually reach with a telescope?**

A geospatial data pipeline that combines satellite night-light data, a light-pollution model,
OpenStreetMap and Dutch open data into a ranked map of astrophotography spots on the Veluwe.

`Python` · `PostGIS` · `SQL` · `Docker` · `MapLibre GL` · `GitHub Pages`

<!-- After the first run: add docs/screenshot.png and the GitHub Pages link here -->
<!-- ![screenshot](docs/screenshot.png) -->
**Live map:** https://michielheijenk.github.io/lichtkaart-veluwe/


## Architecture

```mermaid
flowchart LR
    A[Falchi 2016<br/>GeoTIFF] --> P
    B[NASA Black Marble<br/>VNP46A4 HDF5] --> P
    C[OpenStreetMap<br/>Overpass] --> P
    D[PDOK Natura 2000<br/>OGC API] --> P
    P[Python ingest<br/>rasterio · h5py · osmnx] --> DB[(PostGIS<br/>in Docker)]
    DB --> S[SQL analysis<br/>grid · features · score]
    S --> E[GeoJSON export]
    E --> M[MapLibre web map<br/>GitHub Pages]
```

## Method

The study area is an 80 × 80 km square around Apeldoorn, divided into **25,600 cells of 500 m** (RD New, EPSG:28992).
The grid is generated in SQL (`generate_series` + `ST_MakeEnvelope`); rasters are resampled onto the exact same grid in Python.

Per cell, five factors are scaled to 0–1 and combined into a weighted score:

| Factor | Source | Default weight |
|---|---|---|
| **Darkness**: modelled zenith sky brightness (SQM, mag/arcsec²) | Falchi et al. 2016 | 0.45 |
| **Local darkness**: few direct light sources in the cell | NASA Black Marble | 0.15 |
| **Access**: distance to the nearest public car park (KNN with `<->`) | OpenStreetMap | 0.15 |
| **Open horizon**: share of heath, grassland or farmland instead of forest | OpenStreetMap | 0.15 |
| **Nearby**: distance from home | — | 0.10 |

Weights live in the `score_weights` table, so they can be tuned without changing code (`make rescore`).
Top spots are spread out with `DISTINCT ON` over 3 × 3 km blocks.

### Horizon analysis (AHN4)

The 30 best candidates get a horizon analysis from the observer's point of view: the nearest public car park,
where you can usually stand at night even when the nature area is closed.

- A 0.5 m surface model (DSM: ground + trees + buildings) and terrain model (DTM) are fetched per spot from the PDOK AHN WCS.
- Observer height = DTM ground level + 1 m (a telescope on a tripod).
- For every degree of azimuth, a ray is cast up to 400 m; the steepest angle to the DSM is the horizon in that direction.
- Summary: visible share of the sky (Σ 1 − sin h) and mean horizon height to the south (135–225°).
- `top_spots_final` re-ranks the candidates with a `horizon` weight (default 0.25). The map shows a polar horizon diagram per spot.

The ray casting is pure numpy (`lichtkaart/horizon.py`) and unit-tested on synthetic terrain.

### Travel time from your own address

Visitors type an address, postcode or place in the map. The browser geocodes it with the
PDOK Locatieserver and asks the OSRM table service (hosted by FOSSGIS) for a 1 × 60 matrix:
driving time and road distance to every candidate car park, in a single request.
The distance slider then switches to minutes. Nothing is stored by the site and no API key is needed,
so a static page on GitHub Pages is enough. Times are free-flow (no traffic).

### Validation

The model is checked against ground truth: the RIVM sky-quality station at **Radio Kootwijk**
(Meetnet Hemelhelderheid Nederland, 2011–2014, median 0.57 mcd/m² ≈ 20.7 mag/arcsec² on moonless nights).
See `sql/06_validation.sql` and the `validation` view.

## Quickstart

Requirements: Docker, Python 3.11+, GDAL-compatible wheels (installed with pip), `make`.

```bash
cp .env.example .env
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Download the raw data into data/raw/ (see BOUWGIDS.md, phase 2)

make all      # start PostGIS, ingest, analyse, validate, export
make serve    # http://localhost:8000
```

Individual steps: `make up`, `make init`, `make ingest`, `make sql`, `make validate`, `make export`, `make test`.

## Repository layout

```
lichtkaart/      shared code: config + grid convention, DB helpers, raster helpers, units
ingest/          one script per data source
sql/             analysis, numbered and idempotent
export/          PostGIS -> GeoJSON
map/             static web map (no build step)
tests/           grid convention and unit conversions
```

## Data sources and licences

| Data | Licence |
|---|---|
| Falchi et al. (2016), *The New World Atlas of Artificial Night Sky Brightness*, GFZ Data Services, doi:10.5880/GFZ.1.4.2016.001 | CC BY-NC 4.0 |
| NASA Black Marble VNP46A4 (Román et al. 2018), LAADS DAAC | NASA open data |
| © OpenStreetMap contributors | ODbL |
| Natura 2000 (RVO, via PDOK) | Public domain |
| Actueel Hoogtebestand Nederland AHN4 (Rijkswaterstaat, via PDOK WCS) | CC0 |
| BRT Achtergrondkaart (© Kadaster, via PDOK) | see PDOK |
| RIVM Meetnet Hemelhelderheid, station Radio Kootwijk | RIVM |
| PDOK Locatieserver (geocoding in the browser) | Public domain |
| OSRM routing on OpenStreetMap data, hosted by FOSSGIS (routing.openstreetmap.de) | ODbL data, fair-use service |

Raw data is not included in this repository.

## Limitations

- Falchi models 2015 light emissions; the switch to LED lighting since then is not in it.
- The OSM land cover is a proxy for an open horizon; it does not model the horizon itself.
- Many Veluwe nature areas are closed at night or include quiet zones for wildlife. The map flags Natura 2000 but does not know opening hours.

## Roadmap

- [x] Horizon analysis with the AHN4 elevation model
- [x] Driving time from any address (PDOK + OSRM, client-side)
- [ ] Search the best observing point within ~100 m of each car park
- [ ] Change map: Falchi 2015 vs. latest Black Marble year
- [ ] Night closures as a filter layer
- [ ] Better spreading with `ST_ClusterDBSCAN`
- [ ] Own measurements: sky background from Seestar S50 sessions as extra validation points

## Licence

Code: MIT. Data: see the table above.
