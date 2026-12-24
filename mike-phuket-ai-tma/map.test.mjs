import assert from "node:assert/strict";
import { test } from "node:test";
import {
  cameraFor,
  clusterLabel,
  clusterPins,
  createClusterButton,
  createPinButton,
  categoryFilters,
  emptyLine,
  EMPTY_CATEGORY,
  externalUrl,
  filterAfter,
  keptSelection,
  locateAfter,
  readFix,
  markerOptions,
  onPhuket,
  PHUKET,
  pinCard,
  PIN_COLORS,
  PIN_FALLBACK,
  pinColor,
  pinsFor,
  selectionAfter,
  usablePins,
} from "./map.mjs";

const recommended = {
  name: "Якорная",
  latitude: 7.7622,
  longitude: 98.3055,
  mike_recommends: true,
  photo_url: "https://cdn.example/promthep.jpg",
  category_slug: "beach",
};

const plain = {
  name: "Анапа",
  latitude: 7.8201,
  longitude: 98.298,
  mike_recommends: false,
  photo_url: "https://cdn.example/kata.jpg",
  category_slug: "shop",
};

test("a maps link opens on the mini app origin when it is ours", () => {
  assert.equal(
    externalUrl("/api/places/place-1/maps", "https://tma.example"),
    "https://tma.example/api/places/place-1/maps",
  );
  assert.equal(
    externalUrl("https://maps.example/promthep", "https://tma.example"),
    "https://maps.example/promthep",
  );
});

test("a pin card shows the photo, name, category, plain blurb, and Открыть", () => {
  const card = pinCard({
    id: "yakornaya",
    name: "Якорная",
    category: "Пляж",
    photo_url: "https://cdn.example/promthep.jpg",
    blurb: "Закат",
  });
  assert.equal(card.photoUrl, "https://cdn.example/promthep.jpg");
  assert.equal(card.name, "Якорная");
  assert.equal(card.category, "Пляж");
  assert.equal(card.description, "Закат");
  assert.equal(card.actionLabel, "Открыть");
});

test("Открыть uses the saved maps link, or the pin point when that link is missing", () => {
  const saved = pinCard({
    name: "Якорная",
    category: "Пляж",
    photo_url: "https://cdn.example/promthep.jpg",
    blurb: "Закат",
    maps_url: "https://maps.example/promthep",
    latitude: 7.7622,
    longitude: 98.3055,
  });
  assert.equal(saved.mapsUrl, "https://maps.example/promthep");
  assert.equal(saved.actionLabel, "Открыть");

  const point = pinCard({
    name: "Анапа",
    category: "Магазин",
    photo_url: "https://cdn.example/kata.jpg",
    maps_url: "  ",
    latitude: 7.8201,
    longitude: 98.298,
  });
  assert.equal(
    point.mapsUrl,
    "https://www.google.com/maps/search/?api=1&query=7.8201,98.298",
  );
});

test("a blank blurb is left off the card and a url stays plain text", () => {
  const blank = pinCard({
    name: "Анапа",
    category: "Магазин",
    photo_url: "https://cdn.example/kata.jpg",
    blurb: "  ",
  });
  assert.equal(blank.description, null);

  const linked = pinCard({
    name: "Анапа",
    category: "Магазин",
    photo_url: "https://cdn.example/kata.jpg",
    blurb: "Сайт https://example.com/a",
  });
  assert.equal(linked.description, "Сайт https://example.com/a");
});

test("another pin replaces the card, a map tap clears it, and leaving keeps it", () => {
  assert.equal(selectionAfter("yakornaya", { type: "pin", id: "anapa" }), "anapa");
  assert.equal(selectionAfter("yakornaya", { type: "map" }), null);
  assert.equal(selectionAfter("yakornaya", { type: "keep" }), "yakornaya");
});

test("a pin without coordinates is left off the map", () => {
  const pins = usablePins([recommended, { name: "Пусто", latitude: null, longitude: 98 }]);
  assert.deepEqual(pins, [recommended]);
});

test("the map chips start with Все and then follow the stored categories", () => {
  assert.deepEqual(
    categoryFilters([
      { slug: "beach", label: "Пляж", sort_order: 40 },
      { slug: "cafe", label: "Кафе", sort_order: 10 },
      { slug: "shop", label: "Магазин", sort_order: 50 },
    ]).map((filter) => filter.label),
    ["Все", "Кафе", "Пляж", "Магазин"],
  );
  assert.deepEqual(
    categoryFilters([]).map((filter) => filter.id),
    ["all"],
  );
});

test("Все keeps every pin that has a point", () => {
  const pins = pinsFor(
    [recommended, plain, { name: "Пусто", latitude: null, longitude: 98.3 }],
    "all",
  );
  assert.deepEqual(
    pins.map((pin) => pin.name),
    ["Якорная", "Анапа"],
  );
});

test("a category chip keeps only places with that stored slug", () => {
  const pins = [
    { name: "Якорная", latitude: 7.76, longitude: 98.3, category_slug: "beach" },
    { name: "Кафе", latitude: 7.77, longitude: 98.31, category_slug: "cafe" },
    { name: "Ресторан", latitude: 7.78, longitude: 98.32, category_slug: "restaurant" },
    { name: "Бар", latitude: 7.79, longitude: 98.33, category_slug: "bar" },
    { name: "Лавка", latitude: 7.8, longitude: 98.34, category_slug: "shop" },
    { name: "Тур", latitude: 7.81, longitude: 98.35, category_slug: "excursion" },
    { name: "Мыс", latitude: 7.82, longitude: 98.36, category_slug: "sight" },
    { name: "Будда", latitude: 7.825, longitude: 98.365, category_slug: "sights" },
    { name: "Обменник", latitude: 7.83, longitude: 98.37, category_slug: "exchange" },
    { name: "Байк", latitude: 7.84, longitude: 98.38, category_slug: "vehicle" },
  ];
  assert.deepEqual(pinsFor(pins, "beach").map((pin) => pin.name), ["Якорная"]);
  assert.deepEqual(pinsFor(pins, "cafe").map((pin) => pin.name), ["Кафе"]);
  assert.deepEqual(pinsFor(pins, "restaurant").map((pin) => pin.name), ["Ресторан"]);
  assert.deepEqual(pinsFor(pins, "bar").map((pin) => pin.name), ["Бар"]);
  assert.deepEqual(pinsFor(pins, "shop").map((pin) => pin.name), ["Лавка"]);
  assert.deepEqual(pinsFor(pins, "excursion").map((pin) => pin.name), ["Тур"]);
  assert.deepEqual(pinsFor(pins, "sight").map((pin) => pin.name), ["Мыс"]);
  assert.deepEqual(pinsFor(pins, "exchange").map((pin) => pin.name), ["Обменник"]);
  assert.deepEqual(pinsFor(pins, "vehicle").map((pin) => pin.name), ["Байк"]);
});

test("tapping the active chip returns to Все, and a hidden place card closes", () => {
  assert.equal(filterAfter("all", "beach"), "beach");
  assert.equal(filterAfter("beach", "beach"), "all");
  assert.equal(filterAfter("beach", "all"), "all");
  assert.equal(filterAfter("beach", "cafe"), "cafe");

  const visible = [{ id: "beach-1" }, { id: "cafe-1" }];
  assert.equal(keptSelection("beach-1", visible), "beach-1");
  assert.equal(keptSelection("shop-1", visible), null);
});

test("an empty category returns its line, and a category with pins returns none", () => {
  const beach = [{ name: "Якорная", latitude: 7.76, longitude: 98.3, category_slug: "beach" }];
  assert.equal(emptyLine("beach", []), EMPTY_CATEGORY);
  assert.equal(emptyLine("cafe", []), "Пока нет мест");
  assert.equal(emptyLine("shop", []), "Пока нет мест");
  assert.equal(emptyLine("beach", beach), null);
  assert.equal(emptyLine("all", []), null);
});

test("each stored category has its own pin color, and a recommendation stays larger", () => {
  const colors = Object.values(PIN_COLORS);
  assert.equal(new Set(colors).size, colors.length);
  assert.equal(pinColor("beach"), PIN_COLORS.beach);
  assert.equal(pinColor("cafe"), PIN_COLORS.cafe);
  assert.equal(pinColor("restaurant"), PIN_COLORS.restaurant);
  assert.equal(pinColor("bar"), PIN_COLORS.bar);
  assert.notEqual(pinColor("cafe"), pinColor("restaurant"));
  assert.notEqual(pinColor("excursion"), pinColor("sight"));
  assert.equal(pinColor(""), PIN_FALLBACK);
  assert.equal(pinColor("viewpoint"), pinColor("viewpoint"));
  assert.notEqual(pinColor("viewpoint"), PIN_FALLBACK);

  const strong = markerOptions(recommended);
  const quiet = markerOptions(plain);
  assert.equal(strong.color, PIN_COLORS.beach);
  assert.equal(quiet.color, PIN_COLORS.shop);
  assert.equal(strong.photoUrl, "https://cdn.example/promthep.jpg");
  assert.equal(quiet.photoUrl, "https://cdn.example/kata.jpg");
  assert.ok(strong.size > quiet.size);
  assert.equal(strong.zIndex > quiet.zIndex, true);
  assert.match(strong.title, /Майк рекомендует/);
  assert.equal(quiet.title, "Анапа");
});

function fakeDocument() {
  const make = (tag) => ({
    tag,
    type: "",
    className: "",
    style: {
      setProperty(name, value) {
        this[name] = value;
      },
    },
    children: [],
    attrs: {},
    textContent: "",
    appendChild(child) {
      this.children.push(child);
    },
    setAttribute(name, value) {
      this.attrs[name] = value;
    },
    addEventListener() {},
  });
  return { createElement: make };
}

test("a pin photo is a background, so the map's image rules cannot hide it", () => {
  const button = createPinButton(fakeDocument(), markerOptions(recommended), () => {});
  const photo = button.children[0];
  assert.equal(photo.tag, "span");
  assert.equal(photo.className, "map-pin-photo");
  assert.equal(photo.style.height, "34px");
  assert.equal(button.style["--pin"], PIN_COLORS.beach);
  assert.equal(photo.style.backgroundImage, 'url("https://cdn.example/promthep.jpg")');
  assert.equal(
    button.children.some((child) => child.tag === "img"),
    false,
  );
});

test("one pin centers on that place", () => {
  assert.deepEqual(cameraFor([plain]), {
    center: { lat: 7.8201, lng: 98.298 },
    zoom: 15,
  });
});

test("a tap makes the locate button busy, and another tap during that reading changes nothing", () => {
  const ready = { dot: null, banner: null, button: "ready" };
  const busy = locateAfter(ready, { type: "tap" });
  assert.equal(busy.button, "busy");
  assert.equal(busy.dot, null);
  assert.equal(busy.banner, null);
  assert.deepEqual(locateAfter(busy, { type: "tap" }), busy);
});

test("a fix inside the view places one dot, and a later fix moves it", () => {
  const busy = { dot: null, banner: "Не удалось определить место", button: "busy" };
  const placed = locateAfter(busy, {
    type: "fix",
    latitude: 7.88,
    longitude: 98.39,
    inside: true,
  });
  assert.deepEqual(placed, {
    dot: { latitude: 7.88, longitude: 98.39 },
    banner: null,
    button: "ready",
  });
  const moved = locateAfter(
    { dot: placed.dot, banner: placed.banner, button: "busy" },
    { type: "fix", latitude: 7.9, longitude: 98.4, inside: true },
  );
  assert.deepEqual(moved.dot, { latitude: 7.9, longitude: 98.4 });
  assert.equal(moved.banner, null);
  assert.equal(moved.button, "ready");
});

test("a fix outside the view keeps its banner until the dot comes into view", () => {
  const outside = locateAfter(
    { dot: null, banner: null, button: "busy" },
    { type: "fix", latitude: 13.75, longitude: 100.5, inside: false },
  );
  assert.deepEqual(outside, {
    dot: { latitude: 13.75, longitude: 100.5 },
    banner: "Вы за пределами карты",
    button: "ready",
  });
  const seen = locateAfter(outside, { type: "visible" });
  assert.equal(seen.banner, null);
  assert.deepEqual(seen.dot, outside.dot);
  assert.deepEqual(locateAfter(seen, { type: "visible" }), seen);
});

test("a miss keeps its banner until a later fix is inside the view", () => {
  const missed = locateAfter(
    { dot: null, banner: null, button: "busy" },
    { type: "miss" },
  );
  assert.deepEqual(missed, {
    dot: null,
    banner: "Не удалось определить место",
    button: "ready",
  });
  const waiting = locateAfter(missed, { type: "tap" });
  assert.equal(waiting.banner, "Не удалось определить место");
  assert.equal(waiting.button, "busy");
  const placed = locateAfter(waiting, {
    type: "fix",
    latitude: 7.88,
    longitude: 98.39,
    inside: true,
  });
  assert.equal(placed.banner, null);
});

test("a refusal leaves the pins alone and ignores later taps", () => {
  const refused = locateAfter(
    {
      dot: { latitude: 7.88, longitude: 98.39 },
      banner: "Не удалось определить место",
      button: "busy",
    },
    { type: "refuse" },
  );
  assert.deepEqual(refused, { dot: null, banner: null, button: "hidden" });
  assert.deepEqual(locateAfter(refused, { type: "tap" }), refused);
});

test("a Telegram reading stays off the browser geolocation", async () => {
  const fix = await readFix({
    locationManager: {
      isInited: true,
      isAccessGranted: true,
      getLocation(callback) {
        callback({ latitude: 7.88, longitude: 98.39 });
      },
    },
    geolocation: {
      getCurrentPosition() {
        throw new Error("browser");
      },
    },
  });
  assert.deepEqual(fix, { type: "fix", latitude: 7.88, longitude: 98.39 });
});

test("a denied Telegram reading is a refusal", async () => {
  const result = await readFix({
    locationManager: {
      isInited: true,
      isAccessRequested: true,
      isAccessGranted: false,
      getLocation(callback) {
        callback(null);
      },
    },
    geolocation: {
      getCurrentPosition() {
        throw new Error("browser");
      },
    },
  });
  assert.deepEqual(result, { type: "refuse" });
});

test("a Telegram reading with no position is a miss", async () => {
  const result = await readFix({
    locationManager: {
      isInited: true,
      isAccessGranted: true,
      isAccessRequested: true,
      getLocation(callback) {
        callback(null);
      },
    },
  });
  assert.deepEqual(result, { type: "miss" });
});

test("a browser reading is used when Telegram has no location manager", async () => {
  const fix = await readFix({
    locationManager: null,
    geolocation: {
      getCurrentPosition(success) {
        success({ coords: { latitude: 7.88, longitude: 98.39 } });
      },
    },
  });
  assert.deepEqual(fix, { type: "fix", latitude: 7.88, longitude: 98.39 });
});

test("a denied browser reading is a refusal", async () => {
  const result = await readFix({
    geolocation: {
      getCurrentPosition(_success, failure) {
        failure({ code: 1 });
      },
    },
  });
  assert.deepEqual(result, { type: "refuse" });
});

test("a reading with no browser geolocation is a miss", async () => {
  assert.deepEqual(await readFix({ locationManager: null, geolocation: null }), {
    type: "miss",
  });
});

test("a browser reading with no position is a miss", async () => {
  const result = await readFix({
    geolocation: {
      getCurrentPosition(_success, failure) {
        failure({ code: 2 });
      },
    },
  });
  assert.deepEqual(result, { type: "miss" });
});

test("a Telegram reading waits until the location manager is ready", async () => {
  let ready = false;
  const manager = {
    isInited: false,
    isAccessGranted: true,
    init(callback) {
      ready = true;
      this.isInited = true;
      callback();
    },
    getLocation(callback) {
      callback(ready ? { latitude: 7.88, longitude: 98.39 } : null);
    },
  };
  assert.deepEqual(await readFix({ locationManager: manager }), {
    type: "fix",
    latitude: 7.88,
    longitude: 98.39,
  });
});

test("several pins frame the island, and none falls back to Phuket", () => {
  const framed = cameraFor([recommended, plain]);
  assert.equal(framed.bounds.south, 7.7622);
  assert.equal(framed.bounds.north, 7.8201);
  assert.deepEqual(cameraFor([]), { center: PHUKET, zoom: 11 });
});

test("an off-island place stays on the map, but the first view still frames Phuket", () => {
  const khaoSok = {
    id: "khao-sok",
    name: "Као Сок",
    latitude: 8.9777,
    longitude: 98.6382,
    category_slug: "sight",
  };
  assert.equal(onPhuket(recommended), true);
  assert.equal(onPhuket(khaoSok), false);
  const framed = cameraFor([recommended, plain, khaoSok]);
  assert.equal(framed.bounds.south, 7.7622);
  assert.equal(framed.bounds.north, 7.8201);
  assert.equal(framed.bounds.east, 98.3055);
  assert.deepEqual(
    pinsFor([recommended, plain, khaoSok], "all").map((pin) => pin.name),
    ["Якорная", "Анапа", "Као Сок"],
  );
});

test("a category that sits only off the island still frames those places", () => {
  const phiPhi = { name: "Пхи-Пхи", latitude: 7.7407, longitude: 98.7784 };
  const jamesBond = { name: "Джеймс Бонд", latitude: 8.2745, longitude: 98.5012 };
  const framed = cameraFor([phiPhi, jamesBond], "island");
  assert.equal(framed.bounds.south, 7.7407);
  assert.equal(framed.bounds.north, 8.2745);
  assert.equal(framed.bounds.east, 98.7784);
});

test("an islands chip frames every island, including the ones beside Phuket", () => {
  const coral = { name: "Коралловый", latitude: 7.7451619, longitude: 98.3756325 };
  const phiPhi = { name: "Пхи-Пхи", latitude: 7.7407, longitude: 98.7784 };
  const framed = cameraFor([coral, phiPhi], "island");
  assert.equal(framed.bounds.west, 98.3756325);
  assert.equal(framed.bounds.east, 98.7784);
  const firstView = cameraFor([coral, phiPhi, recommended], "all");
  assert.equal(firstView.bounds.east, 98.3756325);
});

test("nearby pins collapse into one cluster until the map is close", () => {
  const kata = { id: "kata", name: "Ката", latitude: 7.8201, longitude: 98.298 };
  const beside = { id: "beside", name: "Рядом", latitude: 7.8204, longitude: 98.2983 };
  const north = { id: "north", name: "Север", latitude: 8.002, longitude: 98.302 };
  const far = clusterPins([kata, beside, north], 11);
  assert.equal(far.length, 2);
  assert.equal(far.find((group) => group.count === 2).pins.map((pin) => pin.id).sort().join(","), "beside,kata");
  assert.equal(clusterPins([kata, beside, north], 18).length, 3);
  assert.equal(
    clusterPins([kata, beside, north], 11)
      .flatMap((group) => group.pins)
      .map((pin) => pin.id)
      .sort()
      .join(","),
    "beside,kata,north",
  );
});

test("the selected pin stays visible when its neighbours are still clustered", () => {
  const kata = { id: "kata", name: "Ката", latitude: 7.8201, longitude: 98.298 };
  const beside = { id: "beside", name: "Рядом", latitude: 7.8204, longitude: 98.2983 };
  const groups = clusterPins([kata, beside], 11, "kata");
  assert.equal(groups.length, 2);
  assert.equal(groups.find((group) => group.pins[0].id === "kata").count, 1);
});

test("a cluster button names the count in Russian", () => {
  assert.equal(clusterLabel(1), "1 место");
  assert.equal(clusterLabel(2), "2 места");
  assert.equal(clusterLabel(5), "5 мест");
  assert.equal(clusterLabel(21), "21 место");
  const button = createClusterButton(
    fakeDocument(),
    { count: 12, latitude: 7.82, longitude: 98.3, pins: [] },
    () => {},
  );
  assert.equal(button.className, "map-cluster");
  assert.equal(button.textContent, "12");
  assert.equal(button.attrs["aria-label"], "12 мест");
  assert.equal(button.style.width, "48px");
});
