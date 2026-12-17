# Bouwgids: Lichtkaart Veluwe zelf nabouwen

Deze repo is de complete versie. Deze gids helpt je om hem **zelf opnieuw op te bouwen**,
fase voor fase, in een lege repo. Gebruik de bestaande code als spiekbriefje, niet als kopieerbron:
juist het zelf typen en debuggen maakt het jouw project (en je verhaal in een sollicitatiegesprek).

Elke fase heeft:
- **Doel**: wat het oplevert
- **Bouw**: welke bestanden
- **Check**: hoe je weet dat het werkt
- **Valkuilen**: waar je waarschijnlijk tegenaan loopt
- **Commit**: voorstel voor de commit-message

Reken op 4 à 6 avonden in totaal.

---

## Fase 0: Repo en PostGIS in Docker

**Doel:** een draaiende PostGIS-database en een lege repo-structuur.

**Bouw:** `docker-compose.yml`, `.env.example`, `.gitignore`, `Makefile` (alleen `up`, `down`, `psql`), `requirements.txt`.

**Check:**
```bash
cp .env.example .env
make up
make psql
-- in psql:
SELECT postgis_full_version();
```

**Valkuilen:**
- Poort 5432 bezet door een lokale Postgres → zet `POSTGRES_PORT=5433` in `.env`.
- Commentaar achter een waarde in `.env` (`CELL_M=500 # meter`) breekt de Makefile. Commentaar altijd op een eigen regel.

**Commit:** `chore: PostGIS in Docker + projectstructuur`

---

## Fase 1: Het grid (het belangrijkste concept)

**Doel:** één grid dat Python en SQL allebei exact hetzelfde begrijpen.

**Bouw:** `lichtkaart/config.py` (`Grid`, `get_grid`, `ij_from_rowcol`), `sql/00_setup.sql`, `sql/01_grid.sql`, `tests/test_grid.py`.

Het kernidee:
- Een raster (GeoTIFF) telt rijen **van boven** (rij 0 = noordrand).
- In SQL tel je `j` **van onder** (dat leest logischer bij `ST_MakeEnvelope`).
- `j = ny - 1 - rij`. Gaat dit fout, dan staat je hele kaart ondersteboven en klopt elke join net niet.

**Check:**
```bash
make init && make sql   # faalt na 01_grid, dat is nu nog prima
make test
```
```sql
SELECT count(*) FROM grid;                          -- 25600
SELECT ST_Extent(geom) FROM grid;                   -- 154800 429200, 234800 509200
```
Open `grid` in QGIS (Kaartlagen → PostGIS-verbinding) met de PDOK-achtergrondkaart eronder: ligt Apeldoorn in het midden?

**Zelf proberen:** schrijf de test `test_raster_pixel_matches_sql_cell` eerst, vóór je `ij_from_rowcol` implementeert.

**Commit:** `feat: analysegrid in SQL + gedeelde gridconventie met tests`

---

## Fase 2: Ruwe data downloaden

Dit kost vooral wachttijd, dus begin er vroeg mee.

**Falchi-atlas (verplicht)**
1. Ga naar de DOI-pagina: https://doi.org/10.5880/GFZ.1.4.2016.001
2. Vraag toegang aan via het formulier (gratis, voor niet-commercieel gebruik).
3. Download en pak uit. Zet de GeoTIFF (~2,9 GB, meestal `World_Atlas_2015.tif`) in `data/raw/`.

**NASA Black Marble (optioneel, maar maakt het project sterker)**
1. Maak een gratis account aan op https://urs.earthdata.nasa.gov
2. Zoek op LAADS DAAC (https://ladsweb.modaps.eosdis.nasa.gov) naar product **VNP46A4**, Collection 2 / v2.0.
3. Kies het meest recente jaar en tile **h18v03** (daar ligt Nederland in).
4. Zet het `.h5`-bestand in `data/raw/` en pas `BLACKMARBLE_H5` in `.env` aan naar de echte bestandsnaam.

OSM en Natura 2000 haalt het script zelf op.

---

## Fase 3: Rasters inlezen (Falchi + Black Marble)

**Doel:** de tabellen `falchi_values` en `blackmarble_values` met (i, j, val).

**Bouw:** `lichtkaart/raster.py`, `lichtkaart/db.py`, `ingest/falchi.py`, `ingest/blackmarble.py`.

Begrippen die je hier leert:
- **Windowed read:** je leest alleen het stukje rond de Veluwe uit een wereldkaart van 2,9 GB.
- **Herprojectie en resampling:** van graden (EPSG:4326) naar meters (RD New). Bilinear voor Falchi (grovere pixels dan je cellen), average voor Black Marble (fijnere pixels).
- **COPY in plaats van INSERT:** tienduizenden rijen in een fractie van de tijd.

**Check:**
```bash
make falchi
make blackmarble
```
```sql
SELECT count(*), min(val), max(val) FROM falchi_values;
-- Verwacht ~25600 rijen, waarden grofweg 0,1 tot enkele mcd/m².
-- Hoogste waarden rond Apeldoorn, Deventer en Ede; laagste op de Hoge Veluwe.
```

**Valkuilen:**
- `rasterio` installeert niet → gebruik Python 3.11/3.12. De wheels bevatten GDAL, je hebt geen systeem-GDAL nodig.
- Black Marble-waarden lijken 10× te hoog → de `scale_factor` is niet toegepast. Bekijk de attributen met `h5py`: `print(dict(ds.attrs))`.

**Commit:** `feat: ingest Falchi-atlas en Black Marble naar PostGIS`

---

## Fase 4: Vectordata (OSM + Natura 2000)

**Doel:** de tabellen `parkings`, `landcover` en `natura2000`.

**Bouw:** `ingest/osm.py`, `ingest/natura2000.py`.

**Check:**
```bash
make osm          # eerste keer een paar minuten
make natura2000
```
```sql
SELECT count(*) FROM parkings;                       -- duizenden
SELECT class, count(*) FROM landcover GROUP BY 1;    -- open en forest
SELECT DISTINCT naam FROM natura2000;                -- o.a. Veluwe
```

**Valkuilen:**
- Overpass time-outs → gewoon opnieuw draaien, osmnx cachet wat al binnen is.
- De kolomnamen van osmnx verschillen tussen versie 1.x en 2.x; zie `osm_ids()`.
- Bestaat er al een view op `parkings`, dan kan geopandas de tabel niet vervangen. Daarom dropt het script eerst `parkings_public`.

**Commit:** `feat: OSM-parkeerplaatsen, landgebruik en Natura 2000`

---

## Fase 5: De analyse in SQL

**Doel:** per cel alle factoren, een score en een top 15. Dit is het stuk waar je in een gesprek over vertelt.

**Bouw:** `sql/02_cells.sql` t/m `sql/05_top_spots.sql`. Doe ze één voor één en draai elk bestand los:
```bash
docker compose exec -T db psql -U lichtkaart -d lichtkaart -v home_x=194800 -v home_y=469200 -f /sql/03_features.sql
```

Technieken per bestand:
| Bestand | Wat je oefent |
|---|---|
| `02_cells` | joins op een gedeelde sleutel, eenheden omrekenen (mcd/m² → mag/arcsec²) |
| `03_features` | `LATERAL` + KNN (`<->`) voor de dichtstbijzijnde parkeerplaats, `ST_Subdivide` voor snelheid, oppervlakteaandelen met `ST_Intersection` |
| `04_score` | normaliseren op percentielen, `FILTER`-aggregaties, gewichten in een tabel, materialized views |
| `05_top_spots` | `DISTINCT ON` om plekken te spreiden, window functions (`row_number`) |

**Check:**
```sql
EXPLAIN ANALYZE SELECT * FROM cell_features LIMIT 1;  -- of: kijk hoe lang 03 duurt
SELECT * FROM top_spots ORDER BY rank;
```
Klopt de top 15 met je gevoel? Als er een plek tussen staat die je kent als "daar staat een lantaarnpaal", kijk dan welke factor hem omhoog trekt.

**Zelf proberen:**
- Verander een gewicht: `UPDATE score_weights SET weight = 0.3 WHERE factor = 'open';` → `make rescore`.
- Vervang de 3×3 km-blokken door `ST_ClusterDBSCAN`.

**Commit:** `feat: scoremodel en topplekken in SQL`

---

## Fase 6: Validatie

**Doel:** laten zien dat je model niet zomaar iets roept.

**Bouw:** `sql/06_validation.sql`.

```bash
make validate
```
RIVM mat bij Radio Kootwijk een mediaan van 0,57 mcd/m² (≈ 20,7 mag/arcsec²) in nachten zonder maan.
Een verhouding model/meting tussen ~0,5 en 2 is redelijk, gezien de verschillende jaren en het feit dat
de meting ook bewolkte nachten bevat. Schrijf in je README in twee zinnen wat je uitkomst betekent.
Precies dat soort kritische kanttekeningen vallen op bij recruiters.

**Uitbreiding:** noteer bij je Seestar-sessies de achtergrondhelderheid en voeg die als extra meetpunten toe.

**Commit:** `feat: validatie tegen RIVM-meetstation Radio Kootwijk`

---

## Fase 7: De kaart

**Doel:** een interactieve kaart zonder build-stap.

**Bouw:** `export/export_geojson.py`, `map/index.html`, `map/style.css`, `map/app.js`.

```bash
make export
make serve   # http://localhost:8000
```

**Check:** wisselen tussen de lagen werkt, de popups tonen waarden, de top-10-lijst zoomt naar de plek.

**Valkuilen:**
- Open je `index.html` direct als bestand (`file://`), dan blokkeert de browser `fetch`. Gebruik `make serve`.
- `cells.geojson` te groot? Zet `CELL_M=1000` voor een snellere eerste versie.

**Commit:** `feat: MapLibre-kaart met score, lagen en topplekken`

---

## Fase 8: Publiceren

1. Maak de repo op GitHub en push.
2. Settings → Pages → Source: **GitHub Actions**. De workflow `.github/workflows/pages.yml` publiceert `map/`.
3. Maak een screenshot, zet die in `docs/screenshot.png`, en zet de Pages-link bovenaan je README.
4. Controleer dat er geen ruwe data of `.env` in de repo staat (`git status`, `.gitignore`).
5. Heb je een eigen `HOME_X/HOME_Y` ingesteld? Exporteer dan opnieuw met het centrum van Apeldoorn voordat je publiceert, anders staat je huisadres indirect online.

**Commit:** `docs: README, screenshot en GitHub Pages`

---

## Fase 9: Horizonanalyse met AHN4

**Doel:** per kandidaatplek weten hoeveel hemel je echt ziet vanaf de parkeerplaats.

**Bouw:** `lichtkaart/horizon.py` (het rekenwerk, alleen numpy), `tests/test_horizon.py`,
`analysis/horizon.py` (AHN ophalen + wegschrijven), `sql/05_top_spots.sql` (nu met `spot_candidates`), `sql/07_horizon.sql`.

Het idee in drie stappen:
1. **Data:** vraag via de PDOK-WCS alleen een vierkantje AHN op rond de parkeerplaats (DSM 810 × 810 m, DTM 20 × 20 m), in plaats van hele kaartbladen.
2. **Ray casting:** stuur vanaf de waarnemer per graad een "straal" naar buiten. Voor elk punt op de straal: hoek = `atan((hoogte − ooghoogte) / afstand)`. De grootste hoek is de horizon in die richting.
3. **Samenvatten:** het aandeel zichtbare hemel is het gemiddelde van `1 − sin(h)` over alle richtingen; de zuidhorizon is het gemiddelde tussen 135° en 225°.

**Zelf proberen:** schrijf eerst `test_wall_to_the_south`: een muur van 10 m op 50 m afstand moet een horizon van `atan(9/50)` ≈ 10,2° geven. Pas als die slaagt, koppel je de echte AHN-data.

**Draaien (PowerShell):**
```powershell
psqlk @vars -f /sql/05_top_spots.sql
python -m analysis.horizon
psqlk -f /sql/07_horizon.sql
python -m export.export_geojson
```

**Valkuilen:**
- AHN gebruikt een enorm groot getal voor "geen data" (water, gaten). Die waarden moet je wegfilteren, anders lijkt een plas een berg.
- Rij 0 van het raster is de noordkant: `row = (top − y) / res`, niet `(y − bottom) / res`.
- Staat de parkeerplaats onder bomen, dan is de zichtbare hemel bijna 0%. Dat klopt dan ook echt.

**Commit:** `feat: horizonanalyse met AHN4 en herrangschikking`

---

## Wat je hierna kunt toevoegen

- **Beste waarneempunt zoeken:** bereken de horizon niet alleen op de parkeerplaats, maar voor een raster van punten binnen 100 m, en kies het punt met de meeste hemel.
- **Veranderkaart:** Black Marble van meerdere jaren, met trend per cel (`regr_slope` in SQL).
- **Nachtafsluitingen:** een handmatige laag met gebieden die 's nachts dicht zijn.
- **Orchestratie:** vervang de Makefile door Prefect of Dagster: goed voor je data-engineeringverhaal.
