// Lichtkaart Veluwe: web map (MapLibre GL JS, no build step).
// Reads the GeoJSON files that `make export` writes to map/data/.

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
    stops: [18.5, "#fff3b0", 19.5, "#f4a259", 20.3, "#bc4b51", 20.8, "#5b3a8c", 21.3, "#1b2a6b"],
    ticks: ["18,5 lichte hemel", "21,3 donker"],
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

const map = new maplibregl.Map({
  container: "map",
  center: [5.97, 52.21],
  zoom: 9.3,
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

// What the map currently shows: colour metric, distance limit and spots toggle
const state = { metric: "score", maxKm: Infinity, spotsOn: true };
const MAX_SPOTS = 10;

function applyCellFilter() {
  const filters = ["all", ["!=", ["get", METRICS[state.metric].prop], null]];
  if (Number.isFinite(state.maxKm)) {
    filters.push(["<=", ["to-number", ["get", "dist_home_km"], 0], state.maxKm]);
  }
  map.setFilter("cells", filters);
}

function setMetric(metric) {
  state.metric = metric;
  map.setPaintProperty("cells", "fill-color", fillColor(metric));
  applyCellFilter();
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
      <tr><td>Afstand vanaf huis</td><td>${fmt(p.dist_home_km, 1)} km</td></tr>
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

function spotPopup(p, n = p.rank) {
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
  return `<div class="popup">
    <h3>#${n} ${p.name || p.parking_name || "Plek zonder naam"}</h3>
    <table>
      <tr><td>Score</td><td>${fmt(p.score, 3)}</td></tr>
      <tr><td>SQM</td><td>${fmt(p.sqm)} mag/arcsec²</td></tr>
      <tr><td>Bortle (indicatie)</td><td>${fmt(p.bortle, 1)}</td></tr>
      ${horizonRows}
      <tr><td>${hasHorizon ? "Parkeerplaats ↔ donkerste cel" : "Lopen vanaf parkeerplaats"}</td><td>${p.dist_parking} m</td></tr>
      <tr><td>Afstand vanaf huis</td><td>${fmt(p.dist_home_km, 1)} km</td></tr>
      <tr><td>Natura 2000</td><td>${p.in_natura2000 ? "ja, check openstelling" : "nee"}</td></tr>
    </table>${horizonBlock}${nav}</div>`;
}

// All candidate spots get a marker once; renderSpots() decides which are visible.
// The export holds more candidates than are shown, so a small distance limit
// still gives a full list.
let spotItems = [];

function addSpots(spots) {
  spotItems = spots.features.map((f) => {
    const p = f.properties;
    const [lon, lat] = f.geometry.coordinates;
    const popup = new maplibregl.Popup({ offset: 16, maxWidth: "300px" });
    const el = document.createElement("div");
    el.className = "spot-marker";
    const marker = new maplibregl.Marker({ element: el }).setLngLat([lon, lat]).setPopup(popup).addTo(map);
    return { p, lon, lat, popup, marker };
  });
  document.getElementById("toggle-spots").addEventListener("change", (e) => {
    state.spotsOn = e.target.checked;
    renderSpots();
  });
  renderSpots();
}

function renderSpots() {
  const list = document.getElementById("spots");
  list.innerHTML = "";
  const visible = spotItems
    .filter((it) => (it.p.dist_home_km ?? 0) <= state.maxKm)
    .slice(0, MAX_SPOTS);
  const shown = new Set(visible);

  for (const it of spotItems) {
    const on = shown.has(it) && state.spotsOn;
    it.marker.getElement().style.display = on ? "" : "none";
    if (!on) it.popup.remove();
  }

  visible.forEach((it, i) => {
    const n = i + 1;
    const p = it.p;
    it.marker.getElement().textContent = n;
    it.popup.setHTML(spotPopup(p, n));

    const li = document.createElement("li");
    li.innerHTML = `<span class="rank">${n}</span>
      <span><span class="name">${p.name || p.parking_name || "Plek zonder naam"}</span><br>
      <span class="meta">${p.sky_visible_pct != null ? `${p.sky_visible_pct}% hemel zichtbaar` : `${p.dist_parking} m lopen`} · ${fmt(p.dist_home_km, 1)} km</span></span>
      <span class="sqm">${fmt(p.sqm)}</span>`;
    li.addEventListener("click", () => {
      map.flyTo({ center: [it.lon, it.lat], zoom: 13 });
      it.popup.setLngLat([it.lon, it.lat]).addTo(map);
    });
    list.appendChild(li);
  });

  if (!visible.length) {
    list.innerHTML = `<li class="empty">Geen plekken binnen ${state.maxKm} km. Schuif de slider verder open.</li>`;
  }
}

function setupDistanceSlider(cells) {
  const slider = document.getElementById("maxdist");
  const label = document.getElementById("maxdist-value");
  const maxData = Math.ceil(Math.max(...cells.features.map((f) => f.properties.dist_home_km ?? 0)));
  if (!maxData) {
    // Older export without distances: hide the slider instead of showing one that does nothing
    slider.closest("section").hidden = true;
    return;
  }
  slider.max = maxData;

  // Remember the last setting for this browser (silently skipped if storage is blocked)
  let saved = null;
  try { saved = Number(localStorage.getItem("lichtkaart.maxKm")); } catch (e) { /* ignore */ }
  slider.value = saved && saved >= Number(slider.min) && saved <= maxData ? saved : maxData;

  const update = () => {
    const v = Number(slider.value);
    state.maxKm = v >= maxData ? Infinity : v;
    label.textContent = v >= maxData ? `alles (${maxData} km)` : `${v} km`;
    applyCellFilter();
    renderSpots();
    try { localStorage.setItem("lichtkaart.maxKm", String(v)); } catch (e) { /* ignore */ }
  };
  slider.addEventListener("input", update);
  update();
}

function toggleLayer(checkboxId, layerIds) {
  document.getElementById(checkboxId).addEventListener("change", (e) => {
    layerIds.forEach((id) => map.setLayoutProperty(id, "visibility", e.target.checked ? "visible" : "none"));
  });
}

map.on("load", async () => {
  let cells, spots, natura, meta;
  try {
    [cells, spots, natura] = await Promise.all([
      loadJSON("data/cells.geojson"),
      loadJSON("data/top_spots.geojson"),
      loadJSON("data/natura2000.geojson"),
    ]);
  } catch (err) {
    showError("Geen data gevonden. Draai eerst `make export` en open de kaart via `make serve`.");
    console.error(err);
    return;
  }
  meta = await loadJSON("data/meta.json").catch(() => null);

  map.addSource("cells", { type: "geojson", data: cells });
  map.addSource("natura", { type: "geojson", data: natura });

  map.addLayer({ id: "cells", type: "fill", source: "cells", paint: { "fill-color": fillColor("score"), "fill-opacity": 0.6 } });
  map.addLayer({
    id: "natura-line", type: "line", source: "natura",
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
  setupDistanceSlider(cells);

  const v = meta?.validation?.[0];
  if (v) {
    document.getElementById("validation").textContent =
      `Validatie ${v.station}: model ${fmt(v.model_sqm)} vs. gemeten ${fmt(v.measured_sqm)} mag/arcsec² ` +
      `(RIVM-meetnet, 2011–2014).`;
  }
});
