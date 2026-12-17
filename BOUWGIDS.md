# Bouwgids: Lichtkaart Nederland zelf nabouwen

Deze repo is de complete versie. Deze gids helpt je om hem **zelf opnieuw op te bouwen**,
fase voor fase, in een lege repo. Gebruik de bestaande code als spiekbriefje, niet als kopieerbron:
juist het zelf typen en debuggen maakt het jouw project (en je verhaal in een sollicitatiegesprek).

Elke fase heeft:
- **Doel**: wat het oplevert
- **Bouw**: welke bestanden
- **Check**: hoe je weet dat het werkt
- **Valkuilen**: waar je waarschijnlijk tegenaan loopt
- **Commit**: voorstel voor de commit-message

Reken op 6 à 8 avonden in totaal, plus wachttijd voor downloads en de horizonanalyse.

**Tip:** begin klein. Zet in `.env` eerst een bbox van 80 × 80 km rond Apeldoorn
(`XMIN=154500 YMIN=429000 XMAX=234500 YMAX=509000`, zo was de eerste versie) en schaal pas op naar
heel Nederland als alles werkt. Elke stap draait dan in seconden in plaats van minuten.

**Commando's** staan hieronder in PowerShell. Op Linux/macOS en in CI doet de `Makefile` hetzelfde (`make init`, `make sql` enz.).
Definieer per sessie:
```powershell
function psqlk { docker compose exec -T db psql -v ON_ERROR_STOP=1 -U lichtkaart -d lichtkaart @args }
$vars = "-v","xmin=10000","-v","ymin=305000","-v","cell=500","-v","nx=540","-v","ny=640"
```
`$vars` moet passen bij de bbox in `.env`: `nx = (XMAX − XMIN) / CELL_M`, `ny = (YMAX − YMIN) / CELL_M`.

---

## Fase 0: Repo, PostGIS en het tools-image

**Doel:** een draaiende PostGIS-database, een Docker-image met de GIS-commandlinetools, en een lege repo-structuur.

**Bouw:** `docker-compose.yml`, `.env.example`, `.gitignore`, `Makefile`, `requirements.txt`, `tools/Dockerfile`.

Waarom een eigen image? `osmium` (OSM-bestanden filteren) en `tippecanoe` (vector tiles bouwen) zijn
Linux-tools. In Docker draaien ze overal hetzelfde, ook op Windows, zonder iets op je systeem te installeren.
De Dockerfile is *multi-stage*: tippecanoe wordt in een eerste stap uit de broncode gebouwd, alleen het resultaat
gaat mee naar het eindimage.

**Check:**
```powershell
Copy-Item .env.example .env
docker compose up -d --wait
docker build -t lichtkaart-tools tools
psqlk -c "SELECT postgis_full_version();"
docker run --rm lichtkaart-tools tippecanoe --version
```

**Valkuilen:**
- Poort 5432 bezet door een lokale Postgres → zet `POSTGRES_PORT=5433` in `.env`.
- Commentaar achter een waarde in `.env` (`CELL_M=500 # meter`) breekt de Makefile. Commentaar altijd op een eigen regel.
- Docker Desktop zet zijn data standaard op C:. Verplaats de data-map (Settings → Resources) naar een schijf met ruimte.

**Commit:** `chore: PostGIS + tools-image in Docker, projectstructuur`

---

## Fase 1: Landmasker en grid (het belangrijkste concept)

**Doel:** één grid van 500 m-cellen over het Nederlandse land, dat Python en SQL allebei exact hetzelfde begrijpen.

**Bouw:** `lichtkaart/config.py` (`Grid`, `get_grid`, `ij_from_rowcol`), `ingest/boundary.py`,
`sql/00_setup.sql`, `sql/01_grid.sql`, `tests/test_grid.py`.

Drie ideeën:
1. **Bbox, geen cirkel.** De bbox (`XMIN..YMAX` in RD) moet op hele cellen vallen; `get_grid()` controleert dat.
2. **Landmasker.** Een rechthoek om Nederland is voor een groot deel Noordzee en Duitsland. `ingest/boundary.py`
   haalt de CBS-gemeentegrenzen op bij PDOK (die volgen de kustlijn en laten het IJsselmeer weg) en voegt ze samen tot
   `nl_land`. `01_grid.sql` houdt alleen cellen over die dat masker raken. Met `ST_Subdivide` knip je het masker
   eerst in kleine stukjes (`nl_land_sub`): één reuzenpolygoon met duizenden punten maakt elke intersectie traag,
   honderden kleine stukjes met een ruimtelijke index niet.
3. **De gridconventie.** Een raster (GeoTIFF) telt rijen **van boven** (rij 0 = noordrand). In SQL tel je `j`
   **van onder**. `j = ny − 1 − rij`. Gaat dit fout, dan staat je kaart ondersteboven en klopt elke join net niet.
   `cell_id = j * nx + i` blijft gelijk aan de rasterpositie, ook nu er cellen ontbreken.

**Check:**
```powershell
psqlk -f /sql/00_setup.sql
python -m ingest.boundary
psqlk @vars -f /sql/01_grid.sql
python -m pytest
```
```sql
SELECT count(*) FROM grid;                              -- 144451
SELECT round(ST_Area(ST_Union(geom))/1e6) FROM nl_land; -- ~35000 km²
```
Open `grid` in QGIS met de PDOK-achtergrondkaart eronder: volgt het de kust, en zit er geen gat in de Wadden-eilanden?

**Zelf proberen:** schrijf de test `test_raster_pixel_matches_sql_cell` eerst, vóór je `ij_from_rowcol` implementeert.

**Commit:** `feat: landmasker (CBS) en analysegrid met gedeelde gridconventie`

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
Zonder dit bestand blijft de tabel leeg en telt de factor neutraal mee.

**OpenStreetMap**: `ingest/osm.py` downloadt zelf het Nederland-extract van Geofabrik (~1,3 GB) naar `data/raw/`.
Natura 2000 en AHN komen van PDOK.

---

## Fase 3: Rasters inlezen (Falchi + Black Marble)

**Doel:** de tabellen `falchi_values` en `blackmarble_values` met (i, j, val).

**Bouw:** `lichtkaart/raster.py`, `lichtkaart/db.py`, `ingest/falchi.py`, `ingest/blackmarble.py`.

Begrippen die je hier leert:
- **Windowed read:** je leest alleen het stukje Nederland uit een wereldkaart van 2,9 GB.
- **Herprojectie en resampling:** van graden (EPSG:4326) naar meters (RD New). Bilinear voor Falchi (grovere pixels dan je cellen), average voor Black Marble (fijnere pixels).
- **COPY in plaats van INSERT:** honderdduizenden rijen in een paar seconden.

**Check:**
```powershell
python -m ingest.falchi
python -m ingest.blackmarble
```
```sql
SELECT count(*), min(val), max(val) FROM falchi_values;
-- 345600 rijen (de hele bbox, 540 × 640; het grid filtert later op land).
-- Hoogste waarden in de Randstad en bij kassen, laagste op de Wadden en in Drenthe.
```

**Valkuilen:**
- `rasterio` installeert niet → kijk of er voor jouw Python-versie wheels zijn. De wheels bevatten GDAL, je hebt geen systeem-GDAL nodig.
- Black Marble-waarden lijken 10× te hoog → de `scale_factor` is niet toegepast. Bekijk de attributen met `h5py`: `print(dict(ds.attrs))`.

**Commit:** `feat: ingest Falchi-atlas en Black Marble naar PostGIS`

---

## Fase 4: Vectordata (OSM + Natura 2000)

**Doel:** de tabel `parkings`, de rastertabellen `open_values` en `forest_values`, en `natura2000`.

**Bouw:** `ingest/osm.py`, `ingest/natura2000.py`.

Voor een regio werkt de Overpass-API prima. Voor heel Nederland niet: elk bos en elk weiland van het land is te veel
voor een gratis API. Daarom:
1. **osmium in Docker** filtert uit het PBF-bestand alleen wat je nodig hebt (`tags-filter`) en schrijft het als
   GeoJSONSeq (`export`): één feature per regel, dus te streamen.
2. **Parkeerplaatsen** (~250.000) gaan als punten naar PostGIS.
3. **Landgebruik** (~2 miljoen polygonen) gaat *niet* naar PostGIS. Je leest het in batches van 50.000 met
   `pyogrio.open_arrow`, brandt het met `rasterio.features.rasterize` in een raster van 25 m, en middelt dat per
   500 m-cel. Zo krijg je per cel het aandeel open terrein en bos, in minuten in plaats van uren `ST_Intersection`.
   Dit heet een *raster-vector-trade-off*: je ruilt een beetje precisie langs de randen voor een enorme snelheidswinst.

**Check:**
```powershell
python -m ingest.osm          # ~8 minuten
python -m ingest.natura2000
```
```sql
SELECT count(*), count(DISTINCT osm_id) FROM parkings;  -- ~250000, beide gelijk
SELECT count(*), avg(val) FROM open_values;
SELECT count(*) FROM natura2000;                         -- ~200 polygonen
```

**Valkuilen:**
- **osmium schrijft gesloten ways dubbel**: één keer als lijn en één keer als vlak. Zonder ontdubbelen telt elke
  parkeerplaats twee keer en verdubbelt elke join. Het script ontdubbelt op `@type`/`@id` en zet een primary key op
  `osm_id`, zodat een fout luid faalt in plaats van stil verkeerde aantallen geeft.
- `pyogrio.open_arrow` geeft zonder `use_pyarrow=True` een kaal stream-object terug. Installeer `pyarrow`.
- Bestaan er al views op `parkings`, dan kan geopandas de tabel niet vervangen → eerst `DROP TABLE ... CASCADE`.

**Commit:** `feat: OSM uit PBF met osmium, landgebruik gerasteriseerd, Natura 2000`

---

## Fase 5: De analyse in SQL

**Doel:** per cel alle factoren, een score, en ~1000 kandidaatplekken verspreid over het land.
Dit is het stuk waar je in een gesprek over vertelt.

**Bouw:** `sql/02_cells.sql` t/m `sql/05_top_spots.sql`. Doe ze één voor één:
```powershell
foreach ($f in "02_cells","03_features","04_score","05_top_spots") { psqlk @vars -f "/sql/$f.sql"; if ($LASTEXITCODE) { break } }
```

Technieken per bestand:
| Bestand | Wat je oefent |
|---|---|
| `02_cells` | joins op een gedeelde sleutel, eenheden omrekenen (mcd/m² → mag/arcsec²) |
| `03_features` | `LATERAL` + KNN (`<->`) voor de dichtstbijzijnde parkeerplaats, `LEFT JOIN` op de rastertabellen, `EXISTS` voor Natura 2000 |
| `04_score` | normaliseren op percentielen, `FILTER`-aggregaties, gewichten in een tabel, materialized views |
| `05_top_spots` | `DISTINCT ON` (beste cel per 3 × 3 km-blok, één per parkeerplaats), window functions voor de regio-garantie |

Waarom een regio-garantie? Puur op score liggen bijna alle 1000 plekken in Drenthe, Friesland en op de Veluwe.
Iemand in Zeeland of Limburg heeft daar niets aan. Daarom krijgt elk vak van 15 × 15 km zijn beste twee plekken,
en gaat de rest op score.

Afstand zit bewust niet in de score: elke bezoeker vertrekt ergens anders. Dat regelt de kaart (fase 9).

**Check:**
```sql
SELECT count(*), count(DISTINCT parking_id) FROM spot_candidates;  -- 1000, 1000
SELECT * FROM spot_candidates ORDER BY score DESC LIMIT 15;
```
Klopt de top met je gevoel? Als er een plek tussen staat die je kent als "daar staat een lantaarnpaal", kijk dan welke factor hem omhoog trekt.
`03_features` duurt landelijk ~40 seconden; de rest een paar seconden.

**Zelf proberen:**
- Verander een gewicht: `UPDATE score_weights SET weight = 0.3 WHERE factor = 'open';` en draai `04` en `05` opnieuw.
- Vervang de 3 × 3 km-blokken door `ST_ClusterDBSCAN`.

**Commit:** `feat: scoremodel en landelijk gespreide kandidaatplekken in SQL`

---

## Fase 6: Validatie tegen negen meetstations

**Doel:** laten zien dat je model niet zomaar iets roept.

**Bouw:** `sql/06_validation.sql` (tabel `rivm_stations`, views `validation` en `validation_summary`).

Het RIVM had van 2011 tot 2014 een *Meetnet Hemelhelderheid* met negen Sky Quality Meters, van Schiermonnikoog
(0,30 mcd/m²) tot een kassengebied bij Schipluiden (24 mcd/m²). Per station staat in een "Kentallen"-document
(rivm.nl/mhn) de mediaan over de hele nacht zonder maanlicht. Die waarden en coördinaten staan in de tabel.

```powershell
psqlk @vars -f /sql/06_validation.sql
```

Wat je ziet:
- Correlatie op log-schaal **r = 0,93** over acht stations.
- Op het **platteland** zit het model er constant 0,2–0,4 mag naast (te donker). Logisch: de mediaan bevat ook
  bewolkte nachten, en wolken weerkaatsen stadslicht.
- In **Arnhem en Utrecht** is het 1,5 mag lichter dan het model: op 500 m vlakt Falchi de lantaarnpalen naast de meter uit.
- **Vlaardingen** heeft in het RIVM-document dezelfde "hele nacht"-rij als Utrecht, terwijl de eigen voor- en
  na-middernachtwaarden (27 en 25) daar niet bij passen. Daarom staat hij op `reliable = false`.

De kern voor je verhaal: de ranking draait om relatieve donkerte, dus een constante afwijking verandert niet welke
plekken bovenaan staan. Precies dat soort kritische kanttekeningen vallen op bij recruiters.

**Zelf proberen:** zoek één fout in de brondata zoals die bij Vlaardingen. Hoe zou je dat automatisch detecteren?

**Uitbreiding:** noteer bij je Seestar-sessies de achtergrondhelderheid en voeg die als extra rijen toe aan `rivm_stations` (of een eigen tabel).

**Commit:** `feat: validatie tegen alle negen RIVM-meetstations`

---

## Fase 7: Horizonanalyse met AHN4

**Doel:** per kandidaatplek weten hoeveel hemel je echt ziet vanaf de parkeerplaats.

**Bouw:** `lichtkaart/horizon.py` (het rekenwerk, alleen numpy), `tests/test_horizon.py`,
`analysis/horizon.py` (AHN ophalen + wegschrijven), `analysis/names.py`, `sql/07_horizon.sql`.

Het idee in drie stappen:
1. **Data:** vraag via de PDOK-WCS alleen een vierkantje AHN op rond de parkeerplaats (DSM 810 × 810 m, DTM 20 × 20 m), in plaats van hele kaartbladen.
2. **Ray casting:** stuur vanaf de waarnemer per graad een "straal" naar buiten. Voor elk punt op de straal: hoek = `atan((hoogte − ooghoogte) / afstand)`. De grootste hoek is de horizon in die richting.
3. **Samenvatten:** het aandeel zichtbare hemel is het gemiddelde van `1 − sin(h)` over alle richtingen; de zuidhorizon is het gemiddelde tussen 135° en 225°.

Voor 1000 plekken is dit vooral wachten op het netwerk. Daarom haalt het script 4 plekken tegelijk op
(`ThreadPoolExecutor`). Elk bestand wordt eerst als `.part` geschreven en dan met `os.replace` hernoemd: breek je het
script af, dan blijft er geen half bestand in de cache staan dat de volgende keer als "klaar" geldt.

**Zelf proberen:** schrijf eerst `test_wall_to_the_south`: een muur van 10 m op 50 m afstand moet een horizon van `atan(9/50)` ≈ 10,2° geven. Pas als die slaagt, koppel je de echte AHN-data.

**Draaien:**
```powershell
python -m analysis.horizon     # ~15 min, cache ~6 GB in data/ahn_cache (niet op C:)
python -m analysis.names       # plaatsnamen via PDOK Locatieserver, ~10 min, gecachet
psqlk -f /sql/07_horizon.sql
```

**Check:** ~985 van de 1000 plekken krijgen een horizon. De rest ligt op een plek zonder AHN-dekking (vaak water of net over de grens).

**Valkuilen:**
- AHN gebruikt een enorm groot getal voor "geen data" (water, gaten). Die waarden moet je wegfilteren, anders lijkt een plas een berg.
- Rij 0 van het raster is de noordkant: `row = (top − y) / res`, niet `(y − bottom) / res`.
- Staat de parkeerplaats onder bomen, dan is de zichtbare hemel bijna 0%. Dat klopt dan ook echt.

**Commit:** `feat: horizonanalyse met AHN4 en herrangschikking`

---

## Fase 8: De kaart met vector tiles

**Doel:** een interactieve kaart van heel Nederland zonder build-stap en zonder server.

**Bouw:** `export/export_geojson.py`, `export/serve.py`, `map/index.html`, `map/style.css`, `map/app.js`.

145.000 cellen als GeoJSON is ~60 MB: de browser moet alles downloaden voordat er iets verschijnt.
Daarom bouwt `tippecanoe` (in het tools-image) er **vector tiles** van, verpakt in één **PMTiles**-bestand (~18 MB).
MapLibre vraagt met *HTTP range requests* alleen de stukjes van dat bestand op die in beeld zijn.
Er is dus geen tileserver nodig: GitHub Pages ondersteunt range requests.

```powershell
python -m export.export_geojson   # -> map/data/lichtkaart.pmtiles, top_spots.geojson, meta.json
python -m export.serve            # http://localhost:8000
```

**Check:** in de Network-tab van je browser zie je `206 Partial Content` voor `lichtkaart.pmtiles`;
wisselen tussen de lagen werkt, de popups tonen waarden, de lijst toont de 10 beste plekken van Nederland.

**Valkuilen:**
- `python -m http.server` ondersteunt geen range requests → PMTiles laadt niet. Gebruik `export.serve`.
- Open je `index.html` direct als bestand (`file://`), dan blokkeert de browser `fetch`.
- Geen `set_precision` op de tile-lagen: afronden kan polygonen ongeldig maken (de Waddenzee-polygoon van Natura 2000 gaf een `TopologyException`). tippecanoe vereenvoudigt zelf al.
- Verdwijnen cellen op lage zoom? Dat is `--coalesce-densest-as-needed`: tippecanoe voegt kleine cellen samen om tiles klein te houden.

**Commit:** `feat: PMTiles-export en MapLibre-kaart voor heel Nederland`

---

## Fase 9: Reistijd vanaf je eigen adres

**Doel:** de bezoeker typt een adres en ziet de beste plekken binnen X minuten rijden.

**Bouw:** het adresveld en de slider in `map/index.html` en `map/app.js`.

Alles gebeurt in de browser:
1. **Geocoding** met de PDOK Locatieserver (`/free?q=...`): adres → coördinaat.
2. **Kandidaten kiezen:** de 150 dichtstbijzijnde plekken plus de 50 best scorende binnen 200 km. Zo vind je
   zowel de plekken om de hoek als de echt donkere verderop.
3. **Eén routeringsverzoek:** de OSRM-*table service* van FOSSGIS geeft in één keer de rijtijd naar alle 200 punten
   (een 1 × 200-matrix). Geen API-sleutel nodig.
4. **Slider** in minuten filtert de lijst en de markers.

**Check:** typ een adres; de status toont "Reistijd berekend naar … plekken", de slider springt naar minuten en de lijst toont "min rijden".

**Valkuilen:**
- Vraag niet per plek een route op: 200 losse verzoeken is traag en onbeleefd tegen een gratis dienst.
- Markers voor 1000 plekken maken de kaart traag. Maak alleen markers voor zichtbare plekken.

**Privacy:** het adres wordt alleen in de `localStorage` van de bezoeker bewaard en nooit in de repo of op een server
van jou. Zet nooit je eigen huisadres in de configuratie of in gecommitte bestanden.

**Commit:** `feat: reistijd vanaf eigen adres (PDOK + OSRM, client-side)`

---

## Fase 10: Publiceren

1. Maak de repo op GitHub en push.
2. Settings → Pages → Source: **GitHub Actions**. De workflow `.github/workflows/pages.yml` draait eerst de tests en publiceert dan `map/`.
3. Maak een screenshot, zet die in `docs/screenshot.png`, en zet de Pages-link bovenaan je README.
4. Controleer dat er geen ruwe data of `.env` in de repo staat (`git status`, `.gitignore`).
5. Commit-e-mail: gebruik het no-reply-adres van GitHub, dan staat je echte e-mailadres niet in de geschiedenis.
6. Hernoem je de repo (`gh repo rename`), dan verandert de Pages-URL mee. GitHub stuurt de repo-URL door, maar de oude Pages-URL niet: pas links in je README en cv aan.

**Commit:** `docs: README, screenshot en GitHub Pages`

---

## Wat je hierna kunt toevoegen

- **Nachtplanner:** bewolking (Open-Meteo) en maanfase per nacht, zodat de kaart ook zegt *wanneer* je moet gaan.
- **Beste waarneempunt zoeken:** bereken de horizon niet alleen op de parkeerplaats, maar voor een raster van punten binnen 100 m, en kies het punt met de meeste hemel.
- **Veranderkaart:** Black Marble van meerdere jaren, met trend per cel (`regr_slope` in SQL).
- **Nachtafsluitingen:** een laag met gebieden die 's nachts dicht zijn of wildrustgebieden hebben.
- **Orchestratie:** vervang de Makefile door Prefect of Dagster: goed voor je data-engineeringverhaal.
