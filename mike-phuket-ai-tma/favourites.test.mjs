import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  favouritesView,
  heartView,
  loadFavourites,
  openSession,
  savedCountLabel,
  savedScreen,
  setSaved,
  withoutFavourite,
} from "./favourites.mjs";

test("an empty favourites list is an empty state", () => {
  const view = favouritesView([]);

  assert.equal(view.empty, true);
  assert.equal(view.count, 0);
  assert.deepEqual(view.places.rows, []);
  assert.deepEqual(view.services.rows, []);
});

test("saved counts follow Russian plural forms", () => {
  assert.equal(savedCountLabel(1), "1 сохранённый объект");
  assert.equal(savedCountLabel(2), "2 сохранённых объекта");
  assert.equal(savedCountLabel(4), "4 сохранённых объекта");
  assert.equal(savedCountLabel(5), "5 сохранённых объектов");
  assert.equal(savedCountLabel(11), "11 сохранённых объектов");
  assert.equal(savedCountLabel(21), "21 сохранённый объект");
  assert.equal(savedCountLabel(22), "22 сохранённых объекта");
});

test("favourites group by entity kind and keep order inside each group", () => {
  const view = favouritesView([
    {
      kind: "partner",
      id: "p-money",
      name: "Money Shop",
      type_label: "Обмен",
      blurb: "Обмен на Бали",
      logo_url: "https://cdn.example/logo.png",
    },
    {
      kind: "place",
      id: "older",
      name: "Якорная",
      category: "Пляж",
      category_slug: "beach",
      blurb: "Закат",
      photo_url: "https://cdn.example/media/places/placeholder.jpg",
      maps_url: "https://maps.example/promthep",
      mike_recommends: true,
    },
    {
      kind: "partner",
      id: "p-photo",
      name: "Ex24Pro",
      type_label: "Обмен валют",
      logo_url: "https://cdn.example/shop.jpg",
    },
    {
      kind: "landmark",
      id: "cape",
      name: "Мыс Промтхеп",
      category: "Смотровая",
      photo_url: "https://cdn.example/cape.jpg",
    },
  ]);

  assert.equal(view.empty, false);
  assert.equal(view.countLabel, "4 сохранённых объекта");
  assert.deepEqual(
    view.places.rows.map((row) => row.id),
    ["older", "cape"],
  );
  assert.deepEqual(
    view.services.rows.map((row) => row.id),
    ["p-money", "p-photo"],
  );
  assert.equal(view.places.rows[0].imageUrl, "");
  assert.equal(view.places.rows[0].icon, "beach");
  assert.equal(view.places.rows[0].mapsUrl, "https://maps.example/promthep");
  assert.equal(view.places.rows[0].mapsLabel, "На карте");
  assert.equal(view.places.rows[0].blurb, undefined);
  assert.equal(view.places.rows[1].kind, "landmark");
  assert.equal(view.places.rows[1].group, "place");
  assert.equal(view.places.rows[1].mapsLabel, "");
  assert.equal(view.services.rows[0].imageFit, "contain");
  assert.equal(view.services.rows[1].imageFit, "cover");
  assert.equal(view.services.rows[0].blurb, undefined);
  assert.equal(view.services.rows[0].detailsLabel, "Подробнее");
});

test("a place without a map link and a service without a logo stay visible", () => {
  const view = favouritesView([
    { kind: "place", id: "plain", name: "Кафе", category: "Кафе", category_slug: "cafe", maps_url: "  " },
    { kind: "partner", id: "blank", name: "Без логотипа", type_label: "Транспорт", logo_url: "" },
  ]);

  assert.equal(view.places.rows[0].mapsUrl, "");
  assert.equal(view.places.rows[0].icon, "food");
  assert.equal(view.services.count, 1);
  assert.equal(view.services.rows[0].imageUrl, "");
});

test("removing a favourite matches kind and id and leaves the other group", () => {
  const items = [
    { kind: "place", id: "beach" },
    { kind: "partner", id: "beach" },
    { kind: "place", id: "cape" },
  ];

  assert.deepEqual(withoutFavourite(items, { kind: "place", id: "beach" }), [
    { kind: "partner", id: "beach" },
    { kind: "place", id: "cape" },
  ]);
});

test("saved screen keeps loading, error, empty, and ready apart", () => {
  assert.equal(savedScreen({ status: "loading", items: [] }).mode, "loading");
  assert.equal(savedScreen({ status: "loading", items: [{ kind: "place", id: "1", name: "Пляж" }] }).showCount, false);
  const failed = savedScreen({ status: "error" });
  assert.equal(failed.mode, "error");
  assert.equal(failed.message, "Не удалось загрузить избранное");
  assert.equal(failed.retry, "Повторить");
  const empty = savedScreen({ status: "ready", items: [] });
  assert.equal(empty.mode, "empty");
  assert.equal(empty.showCount, false);
  assert.equal(empty.emptyTitle, "Ваше путешествие начинается здесь");
  assert.equal(empty.exploreHref, "#home");
  const ready = savedScreen({
    status: "ready",
    items: [{ kind: "partner", id: "p", name: "Ex24Pro", type_label: "Обмен валют" }],
  });
  assert.equal(ready.mode, "ready");
  assert.equal(ready.showCount, true);
  assert.equal(ready.places.count, 0);
  assert.equal(ready.services.count, 1);
  assert.equal(ready.assistant.draft, "Какие интересные места стоит посетить на Пхукете?");
});

test("the saved screen markup carries the empty state and the library sections", () => {
  const html = readFileSync(new URL("./index.html", import.meta.url), "utf8");
  assert.match(html, /data-saved-empty/);
  assert.match(html, /Ваше путешествие начинается здесь/);
  assert.match(html, /Исследовать Пхукет/);
  assert.match(html, /href="#home"/);
  assert.match(html, /data-saved-loading/);
  assert.match(html, /data-saved-retry/);
  assert.match(html, /saved-empty-mark/);
});

test("the heart is filled only when saved, and a failure keeps that heart", () => {
  assert.deepEqual(heartView({ saved: false, failed: false }), {
    filled: false,
    error: "",
  });
  assert.deepEqual(heartView({ saved: true, failed: false }), {
    filled: true,
    error: "",
  });
  assert.deepEqual(heartView({ saved: false, failed: true }), {
    filled: false,
    error: "Не удалось сохранить",
  });
  assert.deepEqual(heartView({ saved: true, failed: true }), {
    filled: true,
    error: "Не удалось сохранить",
  });
});

test("saving sends the signed choice and returns it", async () => {
  let called;
  const saved = await setSaved({
    id: "place-1",
    saved: true,
    initData: "signed",
    fetch: async (url, options) => {
      called = { url, options };
      return { ok: true, json: async () => ({ saved: true }) };
    },
  });

  assert.equal(called.url, "/api/tma/favourites/place-1");
  assert.equal(called.options.method, "PUT");
  assert.equal(called.options.headers.Authorization, "tma signed");
  assert.deepEqual(JSON.parse(called.options.body), { saved: true });
  assert.equal(saved, true);
});

test("saving a partner hits the partner url and returns the heart", async () => {
  let called;
  const saved = await setSaved({
    kind: "partner",
    id: "partner-1",
    saved: true,
    initData: "signed",
    fetch: async (url, options) => {
      called = { url, options };
      return { ok: true, json: async () => ({ saved: true }) };
    },
  });

  assert.equal(called.url, "/api/tma/favourites/partners/partner-1");
  assert.equal(called.options.method, "PUT");
  assert.equal(called.options.headers.Authorization, "tma signed");
  assert.deepEqual(JSON.parse(called.options.body), { saved: true });
  assert.equal(saved, true);
});

test("a failed save does not report a new heart", async () => {
  await assert.rejects(() =>
    setSaved({
      id: "place-1",
      saved: true,
      initData: "signed",
      fetch: async () => ({
        ok: false,
        status: 401,
        json: async () => ({ saved: true }),
      }),
    }),
  );
});

test("loading favourites sends the signed init data and returns the places", async () => {
  const places = [{ id: "place-1", name: "Якорная" }];
  let called;
  const loaded = await loadFavourites({
    initData: "signed",
    fetch: async (url, options) => {
      called = { url, options };
      return { ok: true, json: async () => places };
    },
  });

  assert.equal(called.url, "/api/tma/favourites");
  assert.equal(called.options.headers.Authorization, "tma signed");
  assert.deepEqual(loaded, places);
});

test("opening a session sends the signed init data", async () => {
  let called;
  await openSession({
    initData: "signed",
    fetch: async (url, options) => {
      called = { url, options };
      return { ok: true };
    },
  });

  assert.equal(called.url, "/api/tma/session");
  assert.equal(called.options.method, "POST");
  assert.equal(called.options.headers.Authorization, "tma signed");
});
