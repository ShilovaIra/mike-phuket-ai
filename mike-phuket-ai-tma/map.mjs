export const PHUKET = { lat: 7.9519, lng: 98.3381 };

export const PHUKET_AREA = {
  south: 7.74,
  north: 8.21,
  west: 98.23,
  east: 98.46,
};

export const CLUSTER_CELL = 48;

export const PIN_FALLBACK = "#3d5270";

export const PIN_COLORS = {
  cafe: "#2f9a5a",
  restaurant: "#0c6b3c",
  bar: "#084f2c",
  beach: "#0c6e7c",
  shop: "#8e315c",
  excursion: "#1a5f9a",
  sight: "#0f3f73",
  exchange: "#7a4e00",
  vehicle: "#4e3eae",
};

const PIN_EXTRAS = ["#1a56b8", "#8a4b12", "#0e7a45", "#6b3d8a", "#9a3d4a"];

export function pinColor(slug) {
  const key = String(slug || "").trim();
  if (PIN_COLORS[key]) return PIN_COLORS[key];
  if (!key) return PIN_FALLBACK;
  let hash = 0;
  for (const char of key) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return PIN_EXTRAS[hash % PIN_EXTRAS.length];
}

const MAPS_SEARCH = "https://www.google.com/maps/search/?api=1&query=";

export function externalUrl(url, origin) {
  return new URL(url, origin).href;
}

export function pinCard(pin) {
  const description = (pin.blurb || "").trim();
  const saved = (pin.maps_url || "").trim();
  return {
    photoUrl: pin.photo_url,
    name: pin.name,
    category: pin.category,
    description: description || null,
    actionLabel: "Открыть",
    mapsUrl: saved || `${MAPS_SEARCH}${pin.latitude},${pin.longitude}`,
  };
}

export function selectionAfter(current, action) {
  if (action.type === "pin") return action.id;
  if (action.type === "map") return null;
  return current;
}

export function readFix({ locationManager, geolocation }) {
  if (!locationManager) {
    if (!geolocation) return Promise.resolve({ type: "miss" });
    return new Promise((resolve) => {
      geolocation.getCurrentPosition(
        (position) => {
          resolve({
            type: "fix",
            latitude: position.coords.latitude,
            longitude: position.coords.longitude,
          });
        },
        (error) => {
          resolve(error.code === 1 ? { type: "refuse" } : { type: "miss" });
        },
      );
    });
  }
  return new Promise((resolve) => {
    const ask = () => locationManager.getLocation((point) => {
      if (point && Number.isFinite(point.latitude) && Number.isFinite(point.longitude)) {
        resolve({ type: "fix", latitude: point.latitude, longitude: point.longitude });
        return;
      }
      const refused = locationManager.isAccessRequested && !locationManager.isAccessGranted;
      resolve(refused ? { type: "refuse" } : { type: "miss" });
    });
    if (typeof locationManager.init === "function" && !locationManager.isInited) {
      locationManager.init(ask);
      return;
    }
    ask();
  });
}

export function locateAfter(state, action) {
  if (action.type === "tap" && state.button === "ready") {
    return { dot: state.dot, banner: state.banner, button: "busy" };
  }
  if (action.type === "fix") {
    return {
      dot: { latitude: action.latitude, longitude: action.longitude },
      banner: action.inside ? null : "Вы за пределами карты",
      button: "ready",
    };
  }
  if (action.type === "refuse") {
    return { dot: null, banner: null, button: "hidden" };
  }
  if (action.type === "miss") {
    return { dot: state.dot, banner: "Не удалось определить место", button: "ready" };
  }
  if (action.type === "visible" && state.banner === "Вы за пределами карты") {
    return { dot: state.dot, banner: null, button: state.button };
  }
  return state;
}

export function usablePins(pins) {
  return (pins || []).filter(
    (pin) => Number.isFinite(pin.latitude) && Number.isFinite(pin.longitude),
  );
}

export const ALL_FILTER = { id: "all", label: "Все" };
export const EMPTY_CATEGORY = "Пока нет мест";

function categoryOrder(a, b) {
  const left = Number.isFinite(a.sort_order) ? a.sort_order : 0;
  const right = Number.isFinite(b.sort_order) ? b.sort_order : 0;
  if (left !== right) return left - right;
  return a.slug < b.slug ? -1 : a.slug > b.slug ? 1 : 0;
}

export function categoryFilters(categories) {
  const chips = (categories || [])
    .filter((item) => item && String(item.slug || "").trim() && String(item.label || "").trim())
    .slice()
    .sort(categoryOrder)
    .map((item) => ({ id: String(item.slug).trim(), label: String(item.label).trim() }));
  return [ALL_FILTER, ...chips];
}

export function pinsFor(pins, filterId) {
  const usable = usablePins(pins);
  if (!filterId || filterId === "all") return usable;
  return usable.filter((pin) => pin.category_slug === filterId);
}

export function filterAfter(current, tapped) {
  if (!tapped || tapped === "all" || tapped === current) return "all";
  return tapped;
}

export function keptSelection(selectedId, pins) {
  if ((pins || []).some((pin) => pin.id === selectedId)) return selectedId;
  return null;
}

export function emptyLine(filterId, pins) {
  if (!filterId || filterId === "all") return null;
  if (pinsFor(pins, filterId).length > 0) return null;
  return EMPTY_CATEGORY;
}

export function markerOptions(pin) {
  const recommended = Boolean(pin.mike_recommends);
  return {
    title: recommended ? `${pin.name}. Майк рекомендует` : pin.name,
    zIndex: recommended ? 2 : 1,
    photoUrl: pin.photo_url || "",
    color: pinColor(pin.category_slug),
    size: recommended ? 34 : 28,
  };
}

export function onPhuket(pin) {
  return (
    Number.isFinite(pin.latitude) &&
    Number.isFinite(pin.longitude) &&
    pin.latitude >= PHUKET_AREA.south &&
    pin.latitude <= PHUKET_AREA.north &&
    pin.longitude >= PHUKET_AREA.west &&
    pin.longitude <= PHUKET_AREA.east
  );
}

export function boundsFor(pins) {
  const usable = usablePins(pins);
  if (usable.length === 0) return null;
  let north = -Infinity;
  let south = Infinity;
  let east = -Infinity;
  let west = Infinity;
  for (const pin of usable) {
    north = Math.max(north, pin.latitude);
    south = Math.min(south, pin.latitude);
    east = Math.max(east, pin.longitude);
    west = Math.min(west, pin.longitude);
  }
  return { north, south, east, west };
}

function cameraFrom(pins) {
  if (pins.length === 0) return { center: PHUKET, zoom: 11 };
  if (pins.length === 1) {
    return {
      center: { lat: pins[0].latitude, lng: pins[0].longitude },
      zoom: 15,
    };
  }
  return { bounds: boundsFor(pins) };
}

export function cameraFor(pins, filterId = "all") {
  const usable = usablePins(pins);
  if (filterId && filterId !== "all") return cameraFrom(usable);
  const island = usable.filter(onPhuket);
  return cameraFrom(island.length ? island : usable);
}

export function worldPoint(latitude, longitude, zoom) {
  const scale = 256 * 2 ** zoom;
  const sin = Math.sin((latitude * Math.PI) / 180);
  const clipped = Math.min(Math.max(sin, -0.9999), 0.9999);
  return {
    x: ((longitude + 180) / 360) * scale,
    y: (0.5 - Math.log((1 + clipped) / (1 - clipped)) / (4 * Math.PI)) * scale,
  };
}

export function clusterPins(pins, zoom, selectedId = null) {
  const usable = usablePins(pins);
  const level = Number.isFinite(zoom) ? zoom : 11;
  const buckets = new Map();
  for (const pin of usable) {
    const point = worldPoint(pin.latitude, pin.longitude, level);
    const key = `${Math.floor(point.x / CLUSTER_CELL)}:${Math.floor(point.y / CLUSTER_CELL)}`;
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push(pin);
  }
  const clustered = [];
  for (const group of buckets.values()) {
    const selected = selectedId ? group.find((pin) => pin.id === selectedId) : null;
    if (selected && group.length > 1) {
      clustered.push(clusterGroup([selected]));
      clustered.push(clusterGroup(group.filter((pin) => pin.id !== selectedId)));
      continue;
    }
    clustered.push(clusterGroup(group));
  }
  return clustered;
}

function clusterGroup(pins) {
  const latitude = pins.reduce((sum, pin) => sum + pin.latitude, 0) / pins.length;
  const longitude = pins.reduce((sum, pin) => sum + pin.longitude, 0) / pins.length;
  return { pins, latitude, longitude, count: pins.length };
}

export function clusterLabel(count) {
  const n = Math.max(0, Number(count) || 0);
  const tens = n % 10;
  const hundreds = n % 100;
  let word = "мест";
  if (tens === 1 && hundreds !== 11) word = "место";
  else if (tens >= 2 && tens <= 4 && (hundreds < 12 || hundreds > 14)) word = "места";
  return `${n} ${word}`;
}

export function clusterSize(count) {
  if (count >= 25) return 52;
  if (count >= 10) return 48;
  return 44;
}

let loader = null;

export function loadMaps(key, documentRef = document) {
  if (!key) return Promise.reject(new Error("missing-key"));
  if (loader) return loader;
  loader = new Promise((resolve, reject) => {
    const callback = "__mikeMapsLoaded";
    window[callback] = () => {
      delete window[callback];
      resolve(window.google.maps);
    };
    const script = documentRef.createElement("script");
    script.async = true;
    script.src =
      "https://maps.googleapis.com/maps/api/js?key=" +
      encodeURIComponent(key) +
      "&loading=async&callback=" +
      callback;
    script.onerror = () => {
      loader = null;
      delete window[callback];
      reject(new Error("maps-script"));
    };
    documentRef.head.appendChild(script);
  });
  return loader;
}

export function createPinButton(documentRef, style, onPin) {
  const button = documentRef.createElement("button");
  button.type = "button";
  button.className = "map-pin";
  button.style.zIndex = String(style.zIndex);
  button.style.width = `${style.size}px`;
  button.style.setProperty("--pin", style.color || PIN_FALLBACK);
  button.setAttribute("aria-label", style.title);
  // Google's map stylesheet targets img, and Telegram then paints only the
  // red background. The photo has to be a background on a plain element.
  const photo = documentRef.createElement("span");
  photo.className = "map-pin-photo";
  photo.style.height = `${style.size}px`;
  if (style.photoUrl) photo.style.backgroundImage = `url("${style.photoUrl}")`;
  button.appendChild(photo);
  button.addEventListener("click", function (event) {
    event.preventDefault();
    event.stopPropagation();
    onPin();
  });
  return button;
}

export function createClusterButton(documentRef, group, onCluster) {
  const button = documentRef.createElement("button");
  const size = clusterSize(group.count);
  button.type = "button";
  button.className = "map-cluster";
  button.style.width = `${size}px`;
  button.style.height = `${size}px`;
  button.setAttribute("aria-label", clusterLabel(group.count));
  button.textContent = String(group.count);
  button.addEventListener("click", function (event) {
    event.preventDefault();
    event.stopPropagation();
    onCluster();
  });
  return button;
}

function placeUserDot(api, map) {
  const overlay = new api.OverlayView();
  overlay.dot = null;
  overlay.onAdd = function () {
    this.mark = document.createElement("span");
    this.mark.className = "map-user-dot";
    this.mark.setAttribute("aria-hidden", "true");
    this.getPanes().overlayMouseTarget.appendChild(this.mark);
  };
  overlay.draw = function () {
    if (!this.mark || !this.dot) return;
    const projection = this.getProjection();
    if (!projection) return;
    const point = projection.fromLatLngToDivPixel(
      new api.LatLng(this.dot.latitude, this.dot.longitude),
    );
    if (!point) return;
    this.mark.style.left = `${point.x}px`;
    this.mark.style.top = `${point.y}px`;
  };
  overlay.onRemove = function () {
    if (this.mark) this.mark.remove();
    this.mark = null;
  };
  map.showUser = (dot) => {
    overlay.dot = dot;
    overlay.setMap(dot ? map : null);
    if (dot) overlay.draw();
  };
  map.seesUser = (dot) => {
    const bounds = map.getBounds();
    if (!dot || !bounds) return false;
    return bounds.contains(new api.LatLng(dot.latitude, dot.longitude));
  };
}

function placePin(api, map, pin, onPin, selection) {
  const style = markerOptions(pin);
  const overlay = new api.OverlayView();
  overlay.pinId = pin.id;
  overlay.onAdd = function () {
    this.button = createPinButton(document, style, () => onPin(pin));
    this.button.classList.toggle("is-on", this.pinId === selection.id);
    this.getPanes().overlayMouseTarget.appendChild(this.button);
  };
  overlay.draw = function () {
    if (!this.button) return;
    const projection = this.getProjection();
    if (!projection) return;
    const point = projection.fromLatLngToDivPixel(new api.LatLng(pin.latitude, pin.longitude));
    if (!point) return;
    this.button.style.left = `${point.x}px`;
    this.button.style.top = `${point.y}px`;
  };
  overlay.onRemove = function () {
    if (this.button) this.button.remove();
    this.button = null;
  };
  overlay.setMap(map);
  return overlay;
}

function zoomToCluster(map, group) {
  const bounds = boundsFor(group.pins);
  if (!bounds) return;
  const tight = bounds.north - bounds.south < 0.0008 && bounds.east - bounds.west < 0.0008;
  if (tight) {
    map.setCenter({ lat: group.latitude, lng: group.longitude });
    map.setZoom(Math.min((map.getZoom() || 11) + 2, 18));
    return;
  }
  map.fitBounds(bounds, 72);
}

function placeCluster(api, map, group) {
  const overlay = new api.OverlayView();
  overlay.onAdd = function () {
    this.button = createClusterButton(document, group, () => zoomToCluster(map, group));
    this.getPanes().overlayMouseTarget.appendChild(this.button);
  };
  overlay.draw = function () {
    if (!this.button) return;
    const projection = this.getProjection();
    if (!projection) return;
    const point = projection.fromLatLngToDivPixel(new api.LatLng(group.latitude, group.longitude));
    if (!point) return;
    this.button.style.left = `${point.x}px`;
    this.button.style.top = `${point.y}px`;
  };
  overlay.onRemove = function () {
    if (this.button) this.button.remove();
    this.button = null;
  };
  overlay.setMap(map);
  return overlay;
}

export async function mountMap({ element, key, pins, filterId = "all", onPin, onMap, maps }) {
  const api = maps || (await loadMaps(key));
  const { Map } = await api.importLibrary("maps");
  const camera = cameraFor(pins, filterId);
  const map = new Map(element, {
    center: camera.center || PHUKET,
    zoom: camera.zoom || 11,
    disableDefaultUI: true,
    zoomControl: true,
    gestureHandling: "greedy",
    clickableIcons: false,
  });
  if (camera.bounds) map.fitBounds(camera.bounds, 48);
  const selection = { id: null };
  const placed = [];
  let current = usablePins(pins);
  let currentFilter = filterId;
  let drawnZoom = null;
  const frame = (next, nextFilter = currentFilter) => {
    currentFilter = nextFilter;
    const cameraNext = cameraFor(next, currentFilter);
    if (cameraNext.bounds) map.fitBounds(cameraNext.bounds, 48);
    else {
      map.setCenter(cameraNext.center || PHUKET);
      map.setZoom(cameraNext.zoom || 11);
    }
  };
  const redraw = () => {
    const zoom = map.getZoom() || 11;
    drawnZoom = zoom;
    for (const overlay of placed) overlay.setMap(null);
    placed.length = 0;
    for (const group of clusterPins(current, zoom, selection.id)) {
      if (group.count === 1) placed.push(placePin(api, map, group.pins[0], onPin, selection));
      else placed.push(placeCluster(api, map, group));
    }
  };
  redraw();
  map.showPins = (next, nextFilter = currentFilter) => {
    current = usablePins(next);
    frame(next, nextFilter);
    redraw();
  };
  map.markPin = (id) => {
    selection.id = id;
    redraw();
  };
  map.addListener("idle", () => {
    const zoom = map.getZoom() || 11;
    if (zoom === drawnZoom) return;
    redraw();
  });
  if (onMap) map.addListener("click", () => onMap());
  placeUserDot(api, map);
  return map;
}
