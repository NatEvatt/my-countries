const PLACES_URL = "maps/places.geojson";
const PROFILES_URL = "data/profiles.json";
const SAVE_URL = "/api/profiles";
const GEOCACHE_URL = "/api/geocaches";
const CACHE_LAYER_KEY = "geocache-layer";
const STORAGE_KEY = "visited-profiles";
const ACTIVE_PROFILE_KEY = "active-profile";
const PROFILE_NAMES = ["Dad", "Mum", "Ozzie", "Margot", "Theo"];
const ALL_VIEW = "All";
const LAND_COLOR = "#d8cbb6";
const OVERLAY_ALPHA = 0.58;
const PROFILE_COLORS = {
  Dad: "#d1492e",
  Mum: "#1f8a70",
  Ozzie: "#d4a017",
  Margot: "#7a4ec2",
  Theo: "#2b6cb0",
};
const MAP_STYLE = "https://tiles.openfreemap.org/styles/liberty";
const WORLD_BOUNDS = [
  [-170, -56],
  [190, 80],
];
const US_BOUNDS = [
  [-125.5, 24.2],
  [-66.4, 49.6],
];

const mapEl = document.getElementById("map");
const tooltipEl = document.getElementById("tooltip");
const listEl = document.getElementById("country-list");
const summaryEl = document.getElementById("summary");
const listPanelEl = document.getElementById("list-panel");
const listToggleEl = document.getElementById("list-toggle");
const listHeadingEl = document.getElementById("list-heading");
const editOpenEl = document.getElementById("edit-open");
const editDoneEl = document.getElementById("edit-done");
const editViewEl = document.getElementById("edit-view");
const editListEl = document.getElementById("edit-list");
const editSummaryEl = document.getElementById("edit-summary");
const editCountEl = document.getElementById("edit-count");
const editHeadingEl = document.getElementById("edit-heading");
const profileHeadingEl = document.getElementById("profile-heading");
const profileSwitcherEl = document.getElementById("profile-switcher");
const editProfileSwitcherEl = document.getElementById("edit-profile-switcher");
const searchEl = document.getElementById("country-search");
const listHintEl = document.getElementById("list-hint");
const legendEl = document.getElementById("legend");
const zoomUsEl = document.getElementById("zoom-us");
const zoomWorldEl = document.getElementById("zoom-world");
const cacheToggleEl = document.getElementById("cache-toggle");
const filterButtons = [...document.querySelectorAll(".filter-button")];

const namesByCode = new Map();
const featuresByCode = new Map();
const profiles = Object.fromEntries(PROFILE_NAMES.map((name) => [name, new Set()]));
let activeProfile = "Dad";
let combinedView = false;
let activeFilter = "all";
let canSaveToFile = false;
let geocaches = [];
let cacheLayerVisible = localStorage.getItem(CACHE_LAYER_KEY) !== "hidden";
let places = null;
let map = null;
let hoveredCode = null;
let activeCode = null;
let mapReady = false;

const UK_NATION_CODES = ["ENG", "SCT", "WLS", "NIR"];

function uniqueCodes(codes) {
  const expanded = [];
  codes.forEach((code) => {
    const value = String(code).trim().toUpperCase();
    if (!value) {
      return;
    }
    if (value === "GB") {
      expanded.push(...UK_NATION_CODES);
      return;
    }
    expanded.push(value);
  });
  return [...new Set(expanded)];
}

function visitedCodes() {
  return profiles[activeProfile];
}

function isStateCode(code) {
  return /^US[A-Z]{2}$/.test(code);
}

function hasStateDetail(set) {
  return [...set].some(isStateCode);
}

function placeVisited(set, code) {
  if (code === "US") {
    return set.has("US") || hasStateDetail(set);
  }
  return set.has(code);
}

function visitorsOf(code) {
  return PROFILE_NAMES.filter((name) => placeVisited(profiles[name], code));
}

function visibleVisitedCodes() {
  if (!combinedView) {
    return [...visitedCodes()];
  }
  return [...new Set(PROFILE_NAMES.flatMap((name) => [...profiles[name]]))];
}

function catalog() {
  const placesList = [...namesByCode.entries()].map(([code, name]) => ({ code, name }));
  if (!placesList.some((place) => place.code === "US")) {
    placesList.push({ code: "US", name: "United States" });
  }
  return placesList.sort((a, b) => a.name.localeCompare(b.name));
}

function hexToRgb(hex) {
  const value = hex.replace("#", "");
  return [0, 2, 4].map((offset) => parseInt(value.slice(offset, offset + 2), 16));
}

function rgbToHex(rgb) {
  return `#${rgb.map((channel) => channel.toString(16).padStart(2, "0")).join("")}`;
}

function blend(base, overlay, alpha) {
  return base.map((channel, index) => Math.round(alpha * overlay[index] + (1 - alpha) * channel));
}

function darken(rgb, amount) {
  return rgb.map((channel) => Math.round(channel * (1 - amount)));
}

function countryFillRgb(code) {
  const visitors = combinedView
    ? visitorsOf(code)
    : placeVisited(visitedCodes(), code)
      ? [activeProfile]
      : [];

  if (visitors.length === 0) {
    return hexToRgb(LAND_COLOR);
  }

  if (!combinedView) {
    return hexToRgb(PROFILE_COLORS[activeProfile]);
  }

  const mixed = visitors
    .map((name) => hexToRgb(PROFILE_COLORS[name]))
    .reduce(
      (total, color) => total.map((channel, index) => channel + color[index]),
      [0, 0, 0]
    )
    .map((channel) => Math.round(channel / visitors.length));
  const alpha = visitors.length === 1 ? OVERLAY_ALPHA : Math.min(0.86, 0.7 + 0.04 * visitors.length);
  return blend(hexToRgb(LAND_COLOR), mixed, alpha);
}

function tooltipText(code, name) {
  if (!combinedView) {
    return name;
  }
  const visitors = visitorsOf(code);
  return visitors.length ? `${name} — ${visitors.join(", ")}` : name;
}

function setFeatureFlag(code, key, value) {
  if (!mapReady || !code || !map.getSource("places")) {
    return;
  }
  map.setFeatureState({ source: "places", id: code }, { [key]: value });
}

function setHovered(code, hovered) {
  if (!hovered || !code) {
    if (hoveredCode && (!code || hoveredCode === code)) {
      setFeatureFlag(hoveredCode, "hover", false);
      hoveredCode = null;
    }
    mapEl.classList.toggle("is-place-hover", Boolean(hoveredCode));
    return;
  }

  if (hoveredCode && hoveredCode !== code) {
    setFeatureFlag(hoveredCode, "hover", false);
  }
  hoveredCode = code;
  setFeatureFlag(code, "hover", true);
  mapEl.classList.add("is-place-hover");
}

function setActive(code) {
  if (activeCode) {
    setFeatureFlag(activeCode, "active", false);
  }
  listEl.querySelectorAll("button.is-active").forEach((button) => button.classList.remove("is-active"));
  activeCode = code || null;

  if (!code) {
    return;
  }

  setFeatureFlag(code, "active", true);
  const button = listEl.querySelector(`button[data-code="${code}"]`);
  if (button) {
    button.classList.add("is-active");
    button.scrollIntoView({ block: "nearest" });
  }
}

function showTooltip(text, event) {
  const frame = mapEl.parentElement.getBoundingClientRect();
  const point = event.point || event;
  const clientX = event.originalEvent ? event.originalEvent.clientX : point.x;
  const clientY = event.originalEvent ? event.originalEvent.clientY : point.y;
  tooltipEl.hidden = false;
  tooltipEl.textContent = text;
  tooltipEl.style.left = `${clientX - frame.left}px`;
  tooltipEl.style.top = `${clientY - frame.top}px`;
}

function hideTooltip() {
  tooltipEl.hidden = true;
}

function setListVisible(visible) {
  document.body.classList.toggle("list-hidden", !visible);
  listPanelEl.hidden = !visible;
  listToggleEl.setAttribute("aria-expanded", String(visible));
  listToggleEl.textContent = visible ? "Hide list" : "Show list";
}

function profilesPayload() {
  return Object.fromEntries(
    PROFILE_NAMES.map((name) => [name, [...profiles[name]].sort()])
  );
}

function visitCounts(codes, missing = []) {
  const missingSet = new Set(missing);
  const present = codes.filter((code) => !missingSet.has(code));
  return {
    countries: present.filter((code) => !isStateCode(code)).length,
    states: present.filter(isStateCode).length,
  };
}

function countPhrase(count, singular, plural, combined) {
  const noun = count === 1 ? singular : plural;
  return combined
    ? `${count} ${noun} visited by at least one person`
    : `${count} ${noun} visited`;
}

function visitCountText(codes, missing = [], combined = false) {
  const { countries, states } = visitCounts(codes, missing);
  return `${countPhrase(countries, "country", "countries", combined)}\n${countPhrase(states, "state", "states", combined)}`;
}

function saveStatusText() {
  const counts = visitCountText([...visitedCodes()]);
  return canSaveToFile
    ? `${counts}\nChanges are saved to data/profiles.json.`
    : `${counts}\nChanges are saved in this browser.`;
}

async function detectSaveApi() {
  try {
    const response = await fetch(SAVE_URL, { method: "GET", cache: "no-store" });
    return response.ok;
  } catch {
    return false;
  }
}

async function saveVisited() {
  const payload = [...visitedCodes()].sort();
  if (canSaveToFile) {
    const response = await fetch(`${SAVE_URL}/${encodeURIComponent(activeProfile)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      throw new Error("Could not save data/profiles.json.");
    }
    return;
  }
  localStorage.setItem(STORAGE_KEY, JSON.stringify(profilesPayload()));
}

function loadSavedProfiles() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return null;
    }
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

function applyProfileData(data) {
  PROFILE_NAMES.forEach((name) => {
    profiles[name] = new Set(uniqueCodes(Array.isArray(data?.[name]) ? data[name] : []));
  });
}

function makeProfileButton(name) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "profile-button";
  button.dataset.profile = name;
  button.textContent = name;
  button.setAttribute("role", "tab");
  button.addEventListener("click", () => setView(name));
  return button;
}

function renderProfileSwitchers() {
  profileSwitcherEl.replaceChildren(
    makeProfileButton(ALL_VIEW),
    ...PROFILE_NAMES.map((name) => makeProfileButton(name))
  );
  editProfileSwitcherEl.replaceChildren(...PROFILE_NAMES.map((name) => makeProfileButton(name)));
  updateProfileButtons();
}

function applyButtonColor(button, active) {
  if (!active) {
    button.style.background = "";
    button.style.borderColor = "";
    button.style.color = "";
    return;
  }

  const color = button.dataset.profile === ALL_VIEW ? "#1d2430" : PROFILE_COLORS[button.dataset.profile];
  button.style.background = color;
  button.style.borderColor = color;
  button.style.color = "#fffaf2";
}

function updateProfileButtons() {
  document.querySelectorAll(".profile-button").forEach((button) => {
    const active = combinedView
      ? button.dataset.profile === ALL_VIEW
      : button.dataset.profile === activeProfile;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-selected", String(active));
    applyButtonColor(button, active);
  });

  document.body.classList.toggle("combined-view", combinedView);
  profileHeadingEl.textContent = combinedView ? ALL_VIEW : activeProfile;
  editHeadingEl.textContent = activeProfile;
  listHeadingEl.textContent = combinedView ? "Everyone's places" : "Visited places";
}

function renderLegend() {
  const items = combinedView
    ? PROFILE_NAMES.map((name) => ({ label: name, color: PROFILE_COLORS[name] }))
    : [{ label: "Visited", color: PROFILE_COLORS[activeProfile] }];
  items.push({ label: "Not visited", color: LAND_COLOR });
  if (geocaches.length > 0) {
    items.push({ label: `${geocaches.length} geocache finds`, color: "#1d2430" });
  }

  legendEl.replaceChildren(
    ...items.map(({ label, color }) => {
      const item = document.createElement("li");
      const swatch = document.createElement("span");
      swatch.className = "swatch";
      swatch.style.background = color;
      item.append(swatch, document.createTextNode(label));
      return item;
    })
  );
}

function setView(name) {
  if (name === ALL_VIEW) {
    combinedView = true;
  } else if (PROFILE_NAMES.includes(name)) {
    combinedView = false;
    activeProfile = name;
  } else {
    return;
  }

  localStorage.setItem(ACTIVE_PROFILE_KEY, name);
  setActive(null);
  hideTooltip();
  updateProfileButtons();
  refreshViews();
}

function renderList() {
  const items = visibleVisitedCodes()
    .map((code) => ({
      code,
      name: namesByCode.get(code) || code,
      visitors: visitorsOf(code),
    }))
    .sort((a, b) => a.name.localeCompare(b.name));

  listEl.replaceChildren(
    ...items.map(({ code, name, visitors }) => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.code = code;
      const nameEl = document.createElement("span");
      nameEl.textContent = name;
      const metaEl = document.createElement("span");
      metaEl.className = "list-meta";
      if (combinedView) {
        const visitorsEl = document.createElement("span");
        visitorsEl.className = "visitors";
        visitors.forEach((visitor) => {
          const dot = document.createElement("span");
          dot.className = "visitor-dot";
          dot.style.background = PROFILE_COLORS[visitor];
          dot.title = visitor;
          visitorsEl.append(dot);
        });
        metaEl.append(visitorsEl);
      }
      const codeEl = document.createElement("span");
      codeEl.className = "code";
      codeEl.textContent = code;
      metaEl.append(codeEl);
      button.append(nameEl, metaEl);
      button.addEventListener("click", () => {
        setActive(code);
        setHovered(code, true);
        framePlace(code);
      });
      button.addEventListener("mouseenter", () => setHovered(code, true));
      button.addEventListener("mouseleave", () => setHovered(code, false));
      item.append(button);
      return item;
    })
  );
}

function paintedPlaces() {
  return {
    type: "FeatureCollection",
    features: places.features.map((feature) => {
      const code = feature.properties.code;
      const rgb = countryFillRgb(code);
      const visited =
        feature.properties.kind === "outline"
          ? combinedView
            ? PROFILE_NAMES.some((name) => placeVisited(profiles[name], "US"))
            : placeVisited(visitedCodes(), "US")
          : visibleVisitedCodes().includes(code) ||
            (!combinedView && placeVisited(visitedCodes(), code)) ||
            (combinedView && visitorsOf(code).length > 0);
      return {
        ...feature,
        id: code,
        properties: {
          ...feature.properties,
          fill: rgbToHex(rgb),
          hoverFill: rgbToHex(darken(rgb, 0.18)),
          visited,
        },
      };
    }),
  };
}

function applyVisited() {
  const missing = [];
  visibleVisitedCodes().forEach((code) => {
    if (!featuresByCode.has(code)) {
      missing.push(code);
    }
  });

  if (mapReady && map.getSource("places")) {
    map.getSource("places").setData(paintedPlaces());
    if (hoveredCode) {
      setFeatureFlag(hoveredCode, "hover", true);
    }
    if (activeCode) {
      setFeatureFlag(activeCode, "active", true);
    }
  }

  const prefix = visitCountText(visibleVisitedCodes(), missing, combinedView);
  summaryEl.textContent =
    missing.length === 0 ? prefix : `${prefix}\nNo map shape for: ${missing.join(", ")}`;
  editSummaryEl.textContent = saveStatusText();
  listHintEl.textContent = combinedView
    ? "Colors show who has been to each place. Shared visits blend those colors."
    : canSaveToFile
      ? `Use Edit list to update ${activeProfile}'s visits in data/profiles.json.`
      : `Use Edit list to update ${activeProfile}'s visits.`;
  renderLegend();
}

function matchesSearch(place, query) {
  if (!query) {
    return true;
  }
  return place.name.toLowerCase().includes(query) || place.code.toLowerCase().includes(query);
}

function matchesFilter(place) {
  const visited = placeVisited(visitedCodes(), place.code);
  if (activeFilter === "visited") {
    return visited;
  }
  if (activeFilter === "unvisited") {
    return !visited;
  }
  return true;
}

function togglePlace(code, checked) {
  const set = visitedCodes();
  if (checked) {
    set.add(code);
  } else {
    set.delete(code);
  }
}

function renderEditor() {
  const query = searchEl.value.trim().toLowerCase();
  const visible = catalog().filter((place) => matchesSearch(place, query) && matchesFilter(place));

  editCountEl.textContent =
    visible.length === 1 ? "1 place shown" : `${visible.length} places shown`;

  editListEl.replaceChildren(
    ...visible.map((place) => {
      const item = document.createElement("li");
      const label = document.createElement("label");
      const visited = placeVisited(visitedCodes(), place.code);
      label.classList.toggle("is-visited", visited);

      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = visited;
      checkbox.addEventListener("change", async () => {
        const previous = new Set(visitedCodes());
        togglePlace(place.code, checkbox.checked);
        try {
          await saveVisited();
          applyVisited();
          renderList();
          renderEditor();
        } catch (error) {
          profiles[activeProfile] = previous;
          refreshViews();
          editSummaryEl.textContent = error.message;
        }
      });

      const nameEl = document.createElement("span");
      nameEl.textContent = place.name;
      const codeEl = document.createElement("span");
      codeEl.className = "code";
      codeEl.textContent = place.code;

      label.append(checkbox, nameEl, codeEl);
      item.append(label);
      return item;
    })
  );
}

function setFilter(filter) {
  activeFilter = filter;
  filterButtons.forEach((button) => {
    const active = button.dataset.filter === filter;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  renderEditor();
}

function setEditMode(enabled) {
  if (enabled && combinedView) {
    return;
  }
  document.body.classList.toggle("edit-mode", enabled);
  editViewEl.hidden = !enabled;
  if (enabled) {
    renderEditor();
    searchEl.focus();
  } else if (map) {
    map.resize();
  }
}

function refreshViews() {
  applyVisited();
  renderList();
  if (!editViewEl.hidden) {
    renderEditor();
  }
}

function cacheCollection() {
  return {
    type: "FeatureCollection",
    features: geocaches.map((cache) => ({
      type: "Feature",
      properties: {
        code: cache.code,
        name: cache.name,
      },
      geometry: {
        type: "Point",
        coordinates: [cache.lon, cache.lat],
      },
    })),
  };
}

function setCacheLayerVisible(visible) {
  cacheLayerVisible = visible;
  localStorage.setItem(CACHE_LAYER_KEY, visible ? "shown" : "hidden");
  cacheToggleEl.classList.toggle("is-active", visible);
  cacheToggleEl.setAttribute("aria-pressed", String(visible));
  cacheToggleEl.textContent = geocaches.length > 0 ? `Caches (${geocaches.length})` : "Caches";
  if (mapReady && map.getLayer("caches")) {
    map.setLayoutProperty("caches", "visibility", visible ? "visible" : "none");
  }
}

function drawGeocaches() {
  if (!mapReady) {
    return;
  }
  const data = cacheCollection();
  if (map.getSource("caches")) {
    map.getSource("caches").setData(data);
  } else {
    map.addSource("caches", { type: "geojson", data });
    map.addLayer({
      id: "caches",
      type: "circle",
      source: "caches",
      paint: {
        "circle-color": "#1d2430",
        "circle-stroke-color": "#fffaf2",
        "circle-stroke-width": 1.2,
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 1, 3, 6, 4.5, 12, 6, 16, 7],
      },
    });
  }
  setCacheLayerVisible(cacheLayerVisible);
}

async function loadGeocaches() {
  try {
    const response = await fetch(GEOCACHE_URL, { cache: "no-store" });
    if (!response.ok) {
      throw new Error("Could not load geocache finds.");
    }
    const payload = await response.json();
    geocaches = Array.isArray(payload.caches) ? payload.caches : [];
    drawGeocaches();
    renderLegend();
  } catch (error) {
    geocaches = [];
    setCacheLayerVisible(cacheLayerVisible);
  }
}

function collectCoordinates(geometry, points = []) {
  if (!geometry) {
    return points;
  }
  if (geometry.type === "Point") {
    points.push(geometry.coordinates);
    return points;
  }
  if (geometry.type === "MultiPoint" || geometry.type === "LineString") {
    geometry.coordinates.forEach((coord) => points.push(coord));
    return points;
  }
  if (geometry.type === "MultiLineString" || geometry.type === "Polygon") {
    geometry.coordinates.forEach((ring) => ring.forEach((coord) => points.push(coord)));
    return points;
  }
  if (geometry.type === "MultiPolygon") {
    geometry.coordinates.forEach((polygon) => {
      polygon.forEach((ring) => ring.forEach((coord) => points.push(coord)));
    });
  }
  return points;
}

function geometryBounds(geometry) {
  const points = collectCoordinates(geometry);
  if (points.length === 0) {
    return null;
  }

  let minLon = Infinity;
  let maxLon = -Infinity;
  let minLat = Infinity;
  let maxLat = -Infinity;
  points.forEach(([lon, lat]) => {
    minLon = Math.min(minLon, lon);
    maxLon = Math.max(maxLon, lon);
    minLat = Math.min(minLat, lat);
    maxLat = Math.max(maxLat, lat);
  });

  if (maxLon - minLon > 180) {
    minLon = Infinity;
    maxLon = -Infinity;
    points.forEach(([lon, lat]) => {
      const shifted = lon < 0 ? lon + 360 : lon;
      minLon = Math.min(minLon, shifted);
      maxLon = Math.max(maxLon, shifted);
    });
  }

  return [
    [minLon, minLat],
    [maxLon, maxLat],
  ];
}

function mapPadding() {
  return { top: 36, right: 36, bottom: 48, left: 36 };
}

function fitBounds(bounds, duration = 700) {
  if (!map || !bounds) {
    return;
  }
  map.fitBounds(bounds, {
    padding: mapPadding(),
    duration,
    maxZoom: 12,
  });
}

function frameUs() {
  fitBounds(US_BOUNDS);
}

function framePlace(code) {
  if (code === "US") {
    frameUs();
    return;
  }
  const feature = featuresByCode.get(code);
  if (!feature) {
    return;
  }
  fitBounds(geometryBounds(feature.geometry));
}

function resetWorldView() {
  fitBounds(WORLD_BOUNDS);
}

function firstSymbolLayerId() {
  const layers = map.getStyle().layers || [];
  const symbol = layers.find((layer) => layer.type === "symbol");
  return symbol ? symbol.id : undefined;
}

function addPlaceLayers() {
  const beforeId = firstSymbolLayerId();
  map.addSource("places", {
    type: "geojson",
    data: paintedPlaces(),
    promoteId: "code",
  });

  map.addLayer(
    {
      id: "places-hit",
      type: "fill",
      source: "places",
      filter: ["!=", ["get", "kind"], "outline"],
      paint: {
        "fill-color": "#000000",
        "fill-opacity": 0,
      },
    },
    beforeId
  );

  map.addLayer(
    {
      id: "places-fill",
      type: "fill",
      source: "places",
      filter: [
        "all",
        ["!=", ["get", "kind"], "outline"],
        ["==", ["get", "visited"], true],
      ],
      paint: {
        "fill-color": [
          "case",
          [
            "any",
            ["boolean", ["feature-state", "hover"], false],
            ["boolean", ["feature-state", "active"], false],
          ],
          ["get", "hoverFill"],
          ["get", "fill"],
        ],
        "fill-opacity": ["interpolate", ["linear"], ["zoom"], 1, 0.62, 7, 0.48, 12, 0.32, 16, 0.22],
      },
    },
    beforeId
  );

  map.addLayer(
    {
      id: "places-line",
      type: "line",
      source: "places",
      filter: ["!=", ["get", "kind"], "outline"],
      paint: {
        "line-color": [
          "case",
          [
            "any",
            ["boolean", ["feature-state", "hover"], false],
            ["boolean", ["feature-state", "active"], false],
            ["==", ["get", "visited"], true],
          ],
          ["coalesce", ["get", "hoverFill"], "#1d2430"],
          "rgba(70, 78, 88, 0.35)",
        ],
        "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.6, 6, 1, 10, 1.3],
        "line-opacity": ["interpolate", ["linear"], ["zoom"], 1, 0.9, 8, 0.55, 12, 0.2],
      },
    },
    beforeId
  );

  map.addLayer(
    {
      id: "us-outline",
      type: "line",
      source: "places",
      filter: ["==", ["get", "code"], "US"],
      paint: {
        "line-color": [
          "case",
          [
            "any",
            ["boolean", ["feature-state", "hover"], false],
            ["boolean", ["feature-state", "active"], false],
            ["==", ["get", "visited"], true],
          ],
          ["get", "fill"],
          "rgba(70, 78, 88, 0.45)",
        ],
        "line-width": [
          "case",
          ["==", ["get", "visited"], true],
          2.2,
          1.1,
        ],
      },
    },
    beforeId
  );
}

function bindMapInteractions() {
  map.on("mousemove", (event) => {
    const cacheHits = cacheLayerVisible
      ? map.queryRenderedFeatures(event.point, { layers: map.getLayer("caches") ? ["caches"] : [] })
      : [];
    if (cacheHits.length > 0) {
      const cache = cacheHits[0].properties;
      setHovered(null, false);
      mapEl.classList.add("is-place-hover");
      showTooltip(`${cache.name} (${cache.code})`, event);
      return;
    }

    const placeHits = map.queryRenderedFeatures(event.point, { layers: ["places-hit"] });
    if (placeHits.length === 0) {
      setHovered(null, false);
      hideTooltip();
      return;
    }

    const feature = placeHits[0];
    const code = feature.properties.code;
    const name = feature.properties.name || code;
    setHovered(code, true);
    showTooltip(tooltipText(code, name), event);
  });

  map.on("mouseleave", () => {
    setHovered(null, false);
    hideTooltip();
  });

  map.on("click", (event) => {
    const cacheHits = cacheLayerVisible
      ? map.queryRenderedFeatures(event.point, { layers: map.getLayer("caches") ? ["caches"] : [] })
      : [];
    if (cacheHits.length > 0) {
      return;
    }
    const placeHits = map.queryRenderedFeatures(event.point, { layers: ["places-hit"] });
    if (placeHits.length === 0) {
      setActive(null);
      return;
    }
    setActive(placeHits[0].properties.code);
  });
}

function waitForMapLoad() {
  return new Promise((resolve) => {
    if (map.loaded()) {
      resolve();
      return;
    }
    map.once("load", resolve);
  });
}

async function init() {
  try {
    if (typeof maplibregl === "undefined") {
      throw new Error("MapLibre could not be loaded.");
    }

    canSaveToFile = await detectSaveApi();
    const [placesResponse, profilesResponse] = await Promise.all([
      fetch(PLACES_URL, { cache: "no-store" }),
      fetch(canSaveToFile ? SAVE_URL : PROFILES_URL, { cache: "no-store" }),
    ]);

    if (!placesResponse.ok || !profilesResponse.ok) {
      throw new Error("Could not load the map or profile lists.");
    }

    places = await placesResponse.json();
    const fileProfiles = await profilesResponse.json();
    places.features.forEach((feature) => {
      const { code, name } = feature.properties;
      namesByCode.set(code, name);
      featuresByCode.set(code, feature);
    });
    namesByCode.set("US", "United States");

    map = new maplibregl.Map({
      container: "map",
      style: MAP_STYLE,
      center: [8, 18],
      zoom: 1.35,
      maxZoom: 20,
      attributionControl: { compact: true },
    });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-left");

    await waitForMapLoad();
    mapReady = true;
    addPlaceLayers();
    bindMapInteractions();
    resetWorldView();

    applyProfileData(canSaveToFile ? fileProfiles : loadSavedProfiles() ?? fileProfiles);

    const savedView = localStorage.getItem(ACTIVE_PROFILE_KEY);
    if (savedView === ALL_VIEW) {
      combinedView = true;
    } else if (PROFILE_NAMES.includes(savedView)) {
      activeProfile = savedView;
    }

    renderProfileSwitchers();
    refreshViews();
    await loadGeocaches();
  } catch (error) {
    summaryEl.textContent = error.message;
  }
}

listToggleEl.addEventListener("click", () => {
  setListVisible(listPanelEl.hidden);
});

zoomUsEl.addEventListener("click", frameUs);
zoomWorldEl.addEventListener("click", resetWorldView);
cacheToggleEl.addEventListener("click", () => setCacheLayerVisible(!cacheLayerVisible));
window.addEventListener("resize", () => {
  if (map) {
    map.resize();
  }
});
editOpenEl.addEventListener("click", () => setEditMode(true));
editDoneEl.addEventListener("click", () => setEditMode(false));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !editViewEl.hidden) {
    setEditMode(false);
  }
});
searchEl.addEventListener("input", renderEditor);
filterButtons.forEach((button) => {
  button.addEventListener("click", () => setFilter(button.dataset.filter));
});

init();
