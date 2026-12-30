const MAP_URL = "maps/world.svg";
const PROFILES_URL = "data/profiles.json";
const SAVE_URL = "/api/profiles";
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
const filterButtons = [...document.querySelectorAll(".filter-button")];

const namesByCode = new Map();
const profiles = Object.fromEntries(PROFILE_NAMES.map((name) => [name, new Set()]));
let activeProfile = "Dad";
let combinedView = false;
let activeFilter = "all";
let canSaveToFile = false;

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

function visitorsOf(code) {
  return PROFILE_NAMES.filter((name) => profiles[name].has(code));
}

function visibleVisitedCodes() {
  if (!combinedView) {
    return [...visitedCodes()];
  }
  return [...new Set(PROFILE_NAMES.flatMap((name) => [...profiles[name]]))];
}

function countryPaths(code) {
  return [...mapEl.querySelectorAll(`path[data-code="${code}"]`)];
}

function catalog() {
  return [...namesByCode.entries()]
    .map(([code, name]) => ({ code, name }))
    .sort((a, b) => a.name.localeCompare(b.name));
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
    : visitedCodes().has(code)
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

function setHovered(code, hovered) {
  countryPaths(code).forEach((path) => path.classList.toggle("is-hovered", hovered));
}

function setActive(code) {
  mapEl.querySelectorAll("path.is-active").forEach((path) => path.classList.remove("is-active"));
  listEl.querySelectorAll("button.is-active").forEach((button) => button.classList.remove("is-active"));

  if (!code) {
    return;
  }

  countryPaths(code).forEach((path) => path.classList.add("is-active"));
  const button = listEl.querySelector(`button[data-code="${code}"]`);
  if (button) {
    button.classList.add("is-active");
    button.scrollIntoView({ block: "nearest" });
  }
}

function showTooltip(text, event) {
  const frame = mapEl.parentElement.getBoundingClientRect();
  tooltipEl.hidden = false;
  tooltipEl.textContent = text;
  tooltipEl.style.left = `${event.clientX - frame.left}px`;
  tooltipEl.style.top = `${event.clientY - frame.top}px`;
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

function saveStatusText() {
  return canSaveToFile
    ? `${visitedCodes().size} visited. Changes are saved to data/profiles.json.`
    : `${visitedCodes().size} visited. Changes are saved in this browser.`;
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
  listHeadingEl.textContent = combinedView ? "Everyone's countries" : "Visited countries";
}

function renderLegend() {
  const items = combinedView
    ? PROFILE_NAMES.map((name) => ({ label: name, color: PROFILE_COLORS[name] }))
    : [{ label: "Visited", color: PROFILE_COLORS[activeProfile] }];
  items.push({ label: "Not visited", color: LAND_COLOR });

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
      });
      button.addEventListener("mouseenter", () => setHovered(code, true));
      button.addEventListener("mouseleave", () => setHovered(code, false));
      item.append(button);
      return item;
    })
  );
}

function bindMapInteractions() {
  mapEl.querySelectorAll("path[data-code]").forEach((path) => {
    const code = path.dataset.code;
    const name = path.dataset.name || code;
    namesByCode.set(code, name);

    path.setAttribute("tabindex", "0");
    path.setAttribute("role", "img");
    path.setAttribute("aria-label", name);

    path.addEventListener("pointerenter", (event) => {
      setHovered(code, true);
      showTooltip(tooltipText(code, name), event);
    });
    path.addEventListener("pointermove", (event) => showTooltip(tooltipText(code, name), event));
    path.addEventListener("pointerleave", () => {
      setHovered(code, false);
      hideTooltip();
    });
    path.addEventListener("focus", () => setHovered(code, true));
    path.addEventListener("blur", () => setHovered(code, false));
    path.addEventListener("click", () => setActive(code));
  });
}

function applyPathColors() {
  mapEl.querySelectorAll("path[data-code]").forEach((path) => {
    const rgb = countryFillRgb(path.dataset.code);
    path.style.setProperty("--fill", rgbToHex(rgb));
    path.style.setProperty("--hover-fill", rgbToHex(darken(rgb, 0.18)));
  });
}

function applyVisited() {
  mapEl.querySelectorAll("path.is-visited").forEach((path) => path.classList.remove("is-visited"));
  applyPathColors();

  const missing = [];
  visibleVisitedCodes().forEach((code) => {
    const paths = countryPaths(code);
    if (paths.length === 0) {
      missing.push(code);
      return;
    }
    paths.forEach((path) => path.classList.add("is-visited"));
  });

  const count = visibleVisitedCodes().length - missing.length;
  const noun = count === 1 ? "country" : "countries";
  const prefix = combinedView ? `${count} ${noun} visited by at least one person` : `${count} ${noun} visited`;
  summaryEl.textContent =
    missing.length === 0 ? prefix : `${prefix}. No map shape for: ${missing.join(", ")}`;
  editSummaryEl.textContent = saveStatusText();
  listHintEl.textContent = combinedView
    ? "Colors show who has been to each country. Shared visits blend those colors."
    : canSaveToFile
      ? `Use Edit list to update ${activeProfile}'s visits in data/profiles.json.`
      : `Use Edit list to update ${activeProfile}'s visits.`;
  renderLegend();
}

function matchesSearch(country, query) {
  if (!query) {
    return true;
  }
  return country.name.toLowerCase().includes(query) || country.code.toLowerCase().includes(query);
}

function matchesFilter(country) {
  const visited = visitedCodes().has(country.code);
  if (activeFilter === "visited") {
    return visited;
  }
  if (activeFilter === "unvisited") {
    return !visited;
  }
  return true;
}

function renderEditor() {
  const query = searchEl.value.trim().toLowerCase();
  const visible = catalog().filter((country) => matchesSearch(country, query) && matchesFilter(country));

  editCountEl.textContent =
    visible.length === 1 ? "1 country shown" : `${visible.length} countries shown`;

  editListEl.replaceChildren(
    ...visible.map((country) => {
      const item = document.createElement("li");
      const label = document.createElement("label");
      const visited = visitedCodes().has(country.code);
      label.classList.toggle("is-visited", visited);

      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = visited;
      checkbox.addEventListener("change", async () => {
        const previous = new Set(visitedCodes());
        if (checkbox.checked) {
          visitedCodes().add(country.code);
        } else {
          visitedCodes().delete(country.code);
        }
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
      nameEl.textContent = country.name;
      const codeEl = document.createElement("span");
      codeEl.className = "code";
      codeEl.textContent = country.code;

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
  }
}

function refreshViews() {
  applyVisited();
  renderList();
  if (!editViewEl.hidden) {
    renderEditor();
  }
}

async function init() {
  try {
    canSaveToFile = await detectSaveApi();
    const [svgResponse, profilesResponse] = await Promise.all([
      fetch(MAP_URL, { cache: "no-store" }),
      fetch(canSaveToFile ? SAVE_URL : PROFILES_URL, { cache: "no-store" }),
    ]);

    if (!svgResponse.ok || !profilesResponse.ok) {
      throw new Error("Could not load the map or profile lists.");
    }

    const svgText = await svgResponse.text();
    const fileProfiles = await profilesResponse.json();
    const parsed = new DOMParser().parseFromString(svgText, "image/svg+xml");
    const svg = parsed.documentElement;

    if (svg.querySelector("parsererror") || svg.nodeName.toLowerCase() !== "svg") {
      throw new Error("The world map SVG could not be parsed.");
    }

    svg.removeAttribute("width");
    svg.removeAttribute("height");
    svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "World map highlighting visited countries");
    mapEl.replaceChildren(document.importNode(svg, true));

    bindMapInteractions();
    applyProfileData(canSaveToFile ? fileProfiles : loadSavedProfiles() ?? fileProfiles);

    const savedView = localStorage.getItem(ACTIVE_PROFILE_KEY);
    if (savedView === ALL_VIEW) {
      combinedView = true;
    } else if (PROFILE_NAMES.includes(savedView)) {
      activeProfile = savedView;
    }

    renderProfileSwitchers();
    refreshViews();
  } catch (error) {
    summaryEl.textContent = error.message;
  }
}

listToggleEl.addEventListener("click", () => {
  setListVisible(listPanelEl.hidden);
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
