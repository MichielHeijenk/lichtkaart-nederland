// Lichtkaart Nederland: web map (MapLibre GL JS + PMTiles, no build step).
// Reads the files that `python -m export.export_geojson` writes to map/data/:
//   lichtkaart.pmtiles  vector tiles: layers "cells" (500 m grid) and "natura2000"
//   top_spots.geojson   ~1000 candidate car parks with horizon profile
//   meta.json           validation and weights

const METRICS = {
  score: {
    label: "Totaalscore (0–1)",
    prop: "score",
    stops: [0.2, "#1d1b4a", 0.4, "#3b3b98", 0.55, "#2e86c1", 0.7, "#48c9b0", 0.85, "#f5e663"],
    ticks: ["minder geschikt", "beste plekken"],
  },
  sqm: {
    label: "Hemelhelderheid (mag/arcsec²)",
    prop: "sqm",
    // Low SQM = bright sky = warm colours; high SQM = dark sky = deep blue
    stops: [18.0, "#fff3b0", 19.0, "#f4a259", 20.0, "#bc4b51", 20.8, "#5b3a8c", 21.4, "#1b2a6b"],
    ticks: ["18,0 lichte hemel", "21,4 donker"],
  },
  bortle: {
    label: "Bortle-klasse (indicatie)",
    prop: "bortle",
    stops: [3, "#1b2a6b", 4, "#5b3a8c", 4.5, "#bc4b51", 5, "#f4a259", 6, "#fff3b0"],
    ticks: ["3", "6+"],
  },
  bm: {
    label: "Lokaal licht, Black Marble (nW/cm²/sr)",
    prop: "bm",
    stops: [0, "#0b1026", 2, "#3730a3", 8, "#a855f7", 25, "#f59e0b", 80, "#fef3c7"],
    ticks: ["0", "80+"],
  },
  open_frac: {
    label: "Open terrein (aandeel van de cel)",
    prop: "open_frac",
    stops: [0, "#0b1026", 0.25, "#1e4d2b", 0.5, "#3f8f4f", 0.75, "#a3c96b", 1, "#f2e8a0"],
    ticks: ["bos/bebouwd", "volledig open"],
  },
};

const MAX_SPOTS = 10;
// Per address: the nearest 150 candidates plus the 50 best of the rest within 200 km.
// That keeps one routing request small (fair use of a free service) and still finds
// the really dark spots that are further away.
const NEAREST = 150;
const BEST_FAR = 50;
const FAR_KM = 200;

const fmt = (v, digits = 2) => (v === null || v === undefined ? "–" : Number(v).toFixed(digits).replace(".", ","));

function showError(message) {
  const el = document.getElementById("error");
  el.textContent = message;
  el.hidden = false;
}

async function loadJSON(path) {
  const resp = await fetch(path);
  if (!resp.ok) throw new Error(`${path}: ${resp.status}`);
  return resp.json();
}

// localStorage can be blocked (private mode, strict settings): then just don't remember
const store = {
  get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* ignore */ } },
  remove: (k) => { try { localStorage.removeItem(k); } catch (e) { /* ignore */ } },
};

// PMTiles: MapLibre asks for "pmtiles://..." tiles, this protocol reads them out of
// the single file with HTTP range requests.
const pmtilesProtocol = new pmtiles.Protocol();
maplibregl.addProtocol("pmtiles", pmtilesProtocol.tile);
const TILES_URL = new URL("data/lichtkaart.pmtiles", location.href).href;

const map = new maplibregl.Map({
  container: "map",
  center: [5.4, 52.2],
  zoom: 6.8,
  minZoom: 5,
  maxBounds: [[1.5, 50.0], [9.5, 54.3]],
  style: {
    version: 8,
    sources: {
      brt: {
        type: "raster",
        tiles: ["https://service.pdok.nl/brt/achtergrondkaart/wmts/v2_0/grijs/EPSG:3857/{z}/{x}/{y}.png"],
        tileSize: 256,
        maxzoom: 19,
        attribution: "Kaartgegevens © Kadaster",
      },
      tiles: {
        type: "vector",
        url: `pmtiles://${TILES_URL}`,
        attribution: "Falchi et al. 2016 · © OpenStreetMap · RVO/PDOK",
      },
    },
    // Darken the basemap: it is a night map
    layers: [{ id: "brt", type: "raster", source: "brt", paint: { "raster-brightness-max": 0.45, "raster-saturation": -0.6 } }],
  },
});
map.addControl(new maplibregl.NavigationControl(), "top-right");
map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-right");

function fillColor(metric) {
  const m = METRICS[metric];
  return ["interpolate", ["linear"], ["to-number", ["get", m.prop]], ...m.stops];
}

function renderLegend(metric) {
  const m = METRICS[metric];
  const colours = m.stops.filter((_, i) => i % 2 === 1);
  document.getElementById("legend").innerHTML = `
    <div class="bar" style="background: linear-gradient(to right, ${colours.join(", ")})"></div>
    <div class="ticks"><span>${m.ticks[0]}</span><span>${m.ticks[1]}</span></div>`;
}

// What the map currently shows. Without an origin: the best spots of the country.
// With an origin: the best spots within maxMin minutes of driving from there.
const state = { metric: "score", maxMin: Infinity, spotsOn: true, origin: null };

function setMetric(metric) {
  state.metric = metric;
  map.setPaintProperty("cells", "fill-color", fillColor(metric));
  map.setFilter("cells", ["!=", ["get", METRICS[metric].prop], null]);
  renderLegend(metric);
}

function cellPopup(p) {
  return `<div class="popup">
    <h3>Cel ${p.cell_id}</h3>
    <table>
      <tr><td>Score</td><td>${fmt(p.score, 3)}</td></tr>
      <tr><td>SQM</td><td>${fmt(p.sqm)} mag/arcsec²</td></tr>
      <tr><td>Bortle (indicatie)</td><td>${fmt(p.bortle, 1)}</td></tr>
      <tr><td>Lokaal licht</td><td>${fmt(p.bm, 1)} nW/cm²/sr</td></tr>
      <tr><td>Open terrein</td><td>${Math.round((p.open_frac ?? 0) * 100)}%</td></tr>
      <tr><td>Bos</td><td>${Math.round((p.forest_frac ?? 0) * 100)}%</td></tr>
      <tr><td>Parkeerplaats</td><td>${p.dist_parking ?? "–"} m</td></tr>
      <tr><td>Natura 2000</td><td>${p.in_natura2000 ? "ja" : "nee"}</td></tr>
    </table></div>`;
}

// Polar horizon diagram, seen from above: north up, east right.
// Centre = zenith (90°), outer circle = horizon (0°).
// Blue = free sky, brown = blocked by trees or buildings.
function horizonSvg(profile) {
  const size = 200, c = size / 2, R = 82;
  const radius = (alt) => R * (1 - Math.max(0, Math.min(90, alt)) / 90);
  const step = 360 / profile.length;
  const points = profile
    .map((alt, i) => {
      const a = (i * step * Math.PI) / 180;
      const r = radius(alt);
      return `${(c + r * Math.sin(a)).toFixed(1)},${(c - r * Math.cos(a)).toFixed(1)}`;
    })
    .join(" ");
  const rings = [30, 60]
    .map((alt) => `<circle cx="${c}" cy="${c}" r="${radius(alt)}" fill="none" stroke="#9aa3c7" stroke-opacity=".35" stroke-dasharray="2 3"/>`)
    .join("");
  const label = (txt, x, y) => `<text x="${x}" y="${y}" fill="#e6e9f5" font-size="11" text-anchor="middle" dominant-baseline="middle">${txt}</text>`;
  // South sector 135°–225°: where the Milky Way core and most targets stand
  const arc = (az) => [c + (R + 4) * Math.sin((az * Math.PI) / 180), c - (R + 4) * Math.cos((az * Math.PI) / 180)];
  const [sx1, sy1] = arc(135), [sx2, sy2] = arc(225);
  return `<svg class="horizon" viewBox="0 0 ${size} ${size}" role="img" aria-label="Horizondiagram">
    <circle cx="${c}" cy="${c}" r="${R}" fill="#5a4326"/>
    <polygon points="${points}" fill="#1f3a8a" stroke="#7aa2ff" stroke-width="1"/>
    ${rings}
    <path d="M ${sx1.toFixed(1)} ${sy1.toFixed(1)} A ${R + 4} ${R + 4} 0 0 1 ${sx2.toFixed(1)} ${sy2.toFixed(1)}" fill="none" stroke="#f5c542" stroke-width="3"/>
    ${label("N", c, c - R - 10)}${label("O", c + R + 10, c)}${label("Z", c, c + R + 11)}${label("W", c - R - 10, c)}
  </svg>`;
}

// "23 min · 18,4 km" for a spot with a route, or a short reason without one
function driveText(drive) {
  return drive ? `${drive.min} min · ${fmt(drive.km, 1)} km` : "geen route gevonden";
}

function spotName(p) {
  return p.name || p.parking_name || "Plek zonder naam";
}

function spotPopup(it, n) {
  const p = it.p;
  const nav = p.parking_lat
    ? `<p><a href="https://www.google.com/maps/dir/?api=1&destination=${p.parking_lat},${p.parking_lon}" target="_blank" rel="noopener">Route naar parkeerplaats ↗</a></p>`
    : "";
  const hasHorizon = Array.isArray(p.horizon_profile) && p.horizon_profile.length > 0;
  const horizonRows = hasHorizon
    ? `<tr><td>Zichtbare hemel</td><td>${p.sky_visible_pct}%</td></tr>
       <tr><td>Horizon zuid (gem.)</td><td>${fmt(p.horizon_south, 1)}°</td></tr>
       <tr><td>Hoogste obstakel</td><td>${fmt(p.horizon_max, 1)}°</td></tr>`
    : "";
  const horizonBlock = hasHorizon
    ? `${horizonSvg(p.horizon_profile)}
       <p class="caption">Horizon vanaf de parkeerplaats (AHN4). Blauw = vrije hemel, bruin = bomen of gebouwen.
       Ringen op 30° en 60°; geel = zuiden.</p>`
    : "";
  const driveRow = state.origin ? `<tr><td>Rijden vanaf vertrekpunt</td><td>${driveText(it.drive)}</td></tr>` : "";
  return `<div class="popup">
    <h3>#${n} ${spotName(p)}</h3>
    <table>
      <tr><td>Score</td><td>${fmt(p.score, 3)}</td></tr>
      <tr><td>SQM</td><td>${fmt(p.sqm)} mag/arcsec²</td></tr>
      <tr><td>Bortle (indicatie)</td><td>${fmt(p.bortle, 1)}</td></tr>
      ${horizonRows}
      <tr><td>${hasHorizon ? "Parkeerplaats ↔ donkerste cel" : "Lopen vanaf parkeerplaats"}</td><td>${p.dist_parking} m</td></tr>
      ${driveRow}
      <tr><td>Natura 2000</td><td>${p.in_natura2000 ? "ja, check openstelling" : "nee"}</td></tr>
    </table>${horizonBlock}${nav}</div>`;
}

// --- Spots ------------------------------------------------------------------
// All candidates are in memory (sorted by score); markers exist only for the
// visible ones, so 1000 candidates cost no DOM elements.
let spotItems = [];
const markers = new Map(); // item -> { marker, popup }

function addSpots(spots) {
  spotItems = spots.features
    .map((f) => {
      const [lon, lat] = f.geometry.coordinates;
      return { p: f.properties, lon, lat };
    })
    .sort((a, b) => (a.p.rank ?? 0) - (b.p.rank ?? 0));
  document.getElementById("toggle-spots").addEventListener("change", (e) => {
    state.spotsOn = e.target.checked;
    renderSpots();
  });
  renderSpots();
}

function visibleSpots() {
  if (!state.origin) return spotItems.slice(0, MAX_SPOTS);
  return spotItems
    .filter((it) => it.drive !== undefined) // only the candidates that were routed
    .filter((it) => (state.maxMin === Infinity ? true : it.drive != null && it.drive.min <= state.maxMin))
    .slice(0, MAX_SPOTS);
}

function markerFor(it) {
  let m = markers.get(it);
  if (!m) {
    const el = document.createElement("div");
    el.className = "spot-marker";
    const popup = new maplibregl.Popup({ offset: 16, maxWidth: "300px" });
    const marker = new maplibregl.Marker({ element: el }).setLngLat([it.lon, it.lat]).setPopup(popup);
    m = { marker, popup };
    markers.set(it, m);
  }
  return m;
}

function renderSpots() {
  const visible = visibleSpots();
  const shown = new Set(state.spotsOn ? visible : []);

  for (const [it, m] of markers) {
    if (!shown.has(it)) {
      m.popup.remove();
      m.marker.remove();
    }
  }

  const list = document.getElementById("spots");
  list.innerHTML = "";
  visible.forEach((it, i) => {
    const n = i + 1;
    const p = it.p;
    const m = markerFor(it);
    m.marker.getElement().textContent = n;
    m.popup.setHTML(spotPopup(it, n));
    if (shown.has(it)) m.marker.addTo(map);

    const where = state.origin ? (it.drive ? `${it.drive.min} min rijden` : "geen route") : `SQM ${fmt(p.sqm)}`;
    const li = document.createElement("li");
    li.innerHTML = `<span class="rank">${n}</span>
      <span><span class="name">${spotName(p)}</span><br>
      <span class="meta">${p.sky_visible_pct != null ? `${p.sky_visible_pct}% hemel zichtbaar` : `${p.dist_parking} m lopen`} · ${where}</span></span>
      <span class="sqm">${fmt(p.sqm)}</span>`;
    li.addEventListener("click", () => {
      map.flyTo({ center: [it.lon, it.lat], zoom: 13 });
      m.popup.setLngLat([it.lon, it.lat]).addTo(map);
    });
    list.appendChild(li);
  });

  if (!visible.length) {
    list.innerHTML = `<li class="empty">Geen plekken binnen ${state.maxMin} min rijden. Schuif de slider verder open.</li>`;
  }
  document.getElementById("spots-title").textContent = state.origin ? "Beste plekken binnen bereik" : "Beste plekken van Nederland";
}

// --- Slider: driving time, only once an origin is set ---------------------
const SLIDER_KEY = "lichtkaart.maxMin";
let sliderMax = 0;

function configureSlider() {
  const input = document.getElementById("maxdist");
  const section = input.closest("section");
  sliderMax = state.origin
    ? Math.ceil(Math.max(0, ...spotItems.map((it) => it.drive?.min).filter(Number.isFinite)))
    : 0;
  section.hidden = !sliderMax;
  if (!sliderMax) {
    state.maxMin = Infinity;
    renderSpots();
    return;
  }
  input.min = Math.min(10, sliderMax);
  input.max = sliderMax;
  const saved = Number(store.get(SLIDER_KEY));
  input.value = saved && saved >= Number(input.min) && saved <= sliderMax ? saved : Math.min(60, sliderMax);
  updateSlider();
}

function updateSlider() {
  const input = document.getElementById("maxdist");
  const v = Number(input.value);
  state.maxMin = v >= sliderMax ? Infinity : v;
  document.getElementById("maxdist-value").textContent = v >= sliderMax ? `alles (${sliderMax} min)` : `${v} min`;
  renderSpots();
  store.set(SLIDER_KEY, String(v));
}

// --- Travel time from an address the visitor types ------------------------
// Everything happens in the browser: this static site has no server and stores nothing.
// Geocoding: PDOK Locatieserver. Routing: the OSRM "table" service hosted by FOSSGIS.
// Both need no API key, so there is nothing secret in this public code.
const GEOCODE_URL = "https://api.pdok.nl/bzk/locatieserver/search/v3_1/free";
const OSRM_TABLE_URL = "https://routing.openstreetmap.de/routed-car/table/v1/driving/";
const ORIGIN_KEY = "lichtkaart.origin";
let originMarker = null;

// Address, postcode, street or place -> { label, lon, lat }, or null if nothing matches
async function geocode(query) {
  const params = new URLSearchParams({
    q: query,
    rows: "1",
    fl: "weergavenaam,centroide_ll",
    fq: "type:(adres OR postcode OR weg OR woonplaats)",
  });
  const doc = (await loadJSON(`${GEOCODE_URL}?${params}`)).response?.docs?.[0];
  const m = doc && /POINT\(([-\d.]+) ([-\d.]+)\)/.exec(doc.centroide_ll);
  return m ? { label: doc.weergavenaam, lon: Number(m[1]), lat: Number(m[2]) } : null;
}

// Straight-line distance in km (haversine): only used to pick which spots to route
function km(lon1, lat1, lon2, lat2) {
  const rad = Math.PI / 180;
  const a = Math.sin(((lat2 - lat1) * rad) / 2) ** 2 +
    Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(((lon2 - lon1) * rad) / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(a));
}

function pickCandidates(origin) {
  const withDist = spotItems.map((it) => ({ it, d: km(origin.lon, origin.lat, it.lon, it.lat) }));
  const nearest = [...withDist].sort((a, b) => a.d - b.d).slice(0, NEAREST).map((x) => x.it);
  const picked = new Set(nearest);
  // spotItems is sorted by score, so the first ones that are left are the best
  const bestFar = withDist.filter((x) => !picked.has(x.it) && x.d <= FAR_KM).slice(0, BEST_FAR).map((x) => x.it);
  return [...nearest, ...bestFar];
}

// One request: a 1 x N matrix from the origin to the picked car parks.
// Returns a drive time per item ({ min, km }, or null if OSRM finds no route).
async function fetchDriveTimes(origin, items) {
  const points = [[origin.lon, origin.lat], ...items.map((it) => [it.p.parking_lon ?? it.lon, it.p.parking_lat ?? it.lat])];
  const coords = points.map(([lon, lat]) => `${lon.toFixed(5)},${lat.toFixed(5)}`).join(";");
  const data = await loadJSON(`${OSRM_TABLE_URL}${coords}?sources=0&annotations=duration,distance`);
  if (data.code !== "Ok") throw new Error(data.message || data.code);
  return items.map((_, k) => {
    const seconds = data.durations[0][k + 1];
    const metres = data.distances[0][k + 1];
    return seconds == null ? null : { min: Math.round(seconds / 60), km: metres / 1000 };
  });
}

function setOriginStatus(text, isError = false) {
  const el = document.getElementById("origin-status");
  el.textContent = text; // textContent, not innerHTML: the label comes from an outside service
  el.classList.toggle("error", isError);
}

function fitToResults() {
  const pts = [[state.origin.lon, state.origin.lat], ...visibleSpots().map((it) => [it.lon, it.lat])];
  const bounds = pts.reduce((b, p) => b.extend(p), new maplibregl.LngLatBounds(pts[0], pts[0]));
  map.fitBounds(bounds, { padding: 60, maxZoom: 11, duration: 800 });
}

async function setOrigin(query) {
  const button = document.querySelector("#origin-form button");
  button.disabled = true;
  try {
    setOriginStatus("Adres zoeken…");
    const origin = await geocode(query);
    if (!origin) {
      setOriginStatus(`Geen adres gevonden voor "${query}". Probeer straat + plaats of een postcode.`, true);
      return;
    }
    setOriginStatus(`Reistijden berekenen vanaf ${origin.label}…`);
    const items = pickCandidates(origin);
    const drives = await fetchDriveTimes(origin, items);

    // Only change the map once both requests worked
    spotItems.forEach((it) => delete it.drive);
    items.forEach((it, k) => (it.drive = drives[k]));
    state.origin = origin;
    if (!originMarker) {
      const el = document.createElement("div");
      el.className = "origin-marker";
      el.title = "Vertrekpunt";
      originMarker = new maplibregl.Marker({ element: el });
    }
    originMarker.setLngLat([origin.lon, origin.lat]).addTo(map);
    const routed = drives.filter(Boolean).length;
    setOriginStatus(`Vanaf ${origin.label}. Reistijd berekend naar ${routed} plekken in de buurt en verderop.`);
    document.getElementById("origin-clear").hidden = false;
    store.set(ORIGIN_KEY, query); // only in this browser, so the next visit starts from here
    configureSlider();
    fitToResults();
  } catch (err) {
    console.error(err);
    setOriginStatus("Reistijden ophalen lukte niet (PDOK of de routeservice is even niet bereikbaar). Probeer het later opnieuw.", true);
  } finally {
    button.disabled = false;
  }
}

function clearOrigin() {
  state.origin = null;
  spotItems.forEach((it) => delete it.drive);
  originMarker?.remove();
  store.remove(ORIGIN_KEY);
  document.getElementById("origin-input").value = "";
  document.getElementById("origin-clear").hidden = true;
  setOriginStatus("Vul een adres in om de beste plekken binnen jouw reistijd te zien.");
  configureSlider();
}

function setupOrigin() {
  const input = document.getElementById("origin-input");
  document.getElementById("origin-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const query = input.value.trim();
    if (query) setOrigin(query);
  });
  document.getElementById("origin-clear").addEventListener("click", clearOrigin);
  document.getElementById("maxdist").addEventListener("input", updateSlider);
  const saved = store.get(ORIGIN_KEY);
  if (saved) {
    input.value = saved;
    setOrigin(saved);
  }
}

function toggleLayer(checkboxId, layerIds) {
  document.getElementById(checkboxId).addEventListener("change", (e) => {
    layerIds.forEach((id) => map.setLayoutProperty(id, "visibility", e.target.checked ? "visible" : "none"));
  });
}

map.on("load", async () => {
  let spots, meta;
  try {
    spots = await loadJSON("data/top_spots.geojson");
  } catch (err) {
    showError("Geen data gevonden. Draai eerst de export en open de kaart via `python -m export.serve`.");
    console.error(err);
    return;
  }
  meta = await loadJSON("data/meta.json").catch(() => null);

  map.addLayer({
    id: "cells", type: "fill", source: "tiles", "source-layer": "cells",
    paint: { "fill-color": fillColor("score"), "fill-opacity": 0.6 },
  });
  map.addLayer({
    id: "natura-line", type: "line", source: "tiles", "source-layer": "natura2000",
    paint: { "line-color": "#7bd389", "line-width": 1.2, "line-dasharray": [3, 2], "line-opacity": 0.8 },
  });

  const select = document.getElementById("metric");
  for (const [key, m] of Object.entries(METRICS)) select.add(new Option(m.label, key));
  select.addEventListener("change", () => setMetric(select.value));
  setMetric("score");

  map.on("click", "cells", (e) => {
    new maplibregl.Popup().setLngLat(e.lngLat).setHTML(cellPopup(e.features[0].properties)).addTo(map);
  });
  map.on("mouseenter", "cells", () => (map.getCanvas().style.cursor = "pointer"));
  map.on("mouseleave", "cells", () => (map.getCanvas().style.cursor = ""));

  toggleLayer("toggle-cells", ["cells"]);
  toggleLayer("toggle-natura", ["natura-line"]);
  addSpots(spots);
  configureSlider();
  setupOrigin();

  const s = meta?.validation_summary;
  if (s) {
    // Rural stations only (measured < 2 mcd/m²): that is where people go stargazing
    const rural = (meta.validation || []).filter((v) => v.reliable && v.measured_median_mcd < 2);
    const off = rural.length
      ? rural.reduce((a, v) => a + v.diff_mag, 0) / rural.length
      : null;
    document.getElementById("validation").textContent =
      `Validatie tegen ${s.stations} RIVM-meetstations (2011–2012): correlatie ${fmt(s.r_log)}` +
      (off !== null ? `; op het platteland toont het model gemiddeld ${fmt(off, 1)} mag te donker.` : ".");
  }
});
