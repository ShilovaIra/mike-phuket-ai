import assert from "node:assert/strict";
import { test } from "node:test";
import {
  catalogView,
  directoryView,
  EMPTY_PHOTO,
  homeView,
  partnerOfferView,
  partnerPage,
  partnerProfile,
  placeView,
} from "./catalog.mjs";

const recommended = {
  name: "Якорная",
  category: "Пляж",
  blurb: "Закат",
  maps_url: "https://maps.example/promthep",
  photo_url: "https://cdn.example/promthep.jpg",
  mike_recommends: true,
};

const plain = {
  name: "Анапа",
  category: "Магазин",
  blurb: "",
  maps_url: "https://maps.example/kata",
  photo_url: "https://cdn.example/kata.jpg",
  mike_recommends: false,
};

test("home cards show the recommend badge only on a recommended place", () => {
  const view = catalogView([recommended, plain]);

  assert.equal(view.cards[0].badge, true);
  assert.equal(view.cards[1].badge, false);
  assert.equal(view.cards[0].name, "Якорная");
  assert.equal(view.cards[0].photoUrl, "https://cdn.example/promthep.jpg");
});

test("a place without a photo uses the admin placeholder", () => {
  const fromCatalog = catalogView([
    { ...plain, photo_url: "https://cdn.example/media/places/placeholder.jpg" },
  ]);
  assert.equal(fromCatalog.cards[0].photoUrl, EMPTY_PHOTO);

  const fromPlace = placeView({ ...plain, photo_url: "" });
  assert.equal(fromPlace.photoUrl, EMPTY_PHOTO);
});

test("an empty catalog is an empty state", () => {
  const view = catalogView([]);

  assert.equal(view.empty, true);
  assert.deepEqual(view.cards, []);
});

test("recommendations rows show each partner, then unbound Mike picks, with a heart only when saved", () => {
  const partners = [
    {
      id: "p-esim",
      name: "Mike eSIM",
      blurb: "Связь в любой стране",
      logo_url: "",
      sort_order: 2,
      type_label: "eSIM",
    },
    {
      id: "p-money",
      name: "Money Shop",
      blurb: "Обмен на Бали",
      logo_url: "https://cdn.example/logo.png",
      sort_order: 1,
      type_label: "Обмен",
    },
  ];
  const places = [
    {
      ...recommended,
      id: "kassa",
      name: "Касса",
      partner: { id: "p-money", name: "Money Shop" },
    },
    { ...recommended, id: "yakornaya", name: "Якорная", partner: null },
    { ...plain, id: "anapa", name: "Анапа", partner: null },
  ];

  const view = directoryView(partners, places, {
    places: ["yakornaya"],
    partners: ["p-money"],
  });

  assert.deepEqual(view.recommendations, [
    {
      kind: "partner",
      id: "p-money",
      name: "Money Shop",
      subtitle: "Обмен",
      blurb: "Обмен на Бали",
      imageUrl: "https://cdn.example/logo.png",
      saved: true,
    },
    {
      kind: "partner",
      id: "p-esim",
      name: "Mike eSIM",
      subtitle: "eSIM",
      blurb: "Связь в любой стране",
      imageUrl: "",
      saved: false,
    },
    {
      kind: "place",
      id: "yakornaya",
      name: "Якорная",
      subtitle: "Пляж",
      blurb: "Закат",
      imageUrl: "https://cdn.example/promthep.jpg",
      saved: true,
    },
  ]);
});

test("the places list is unbound places only, recommended first", () => {
  const places = [
    { ...plain, id: "anapa", name: "Анапа", partner: null },
    {
      ...plain,
      id: "kassa",
      name: "Касса",
      partner: { id: "p-money", name: "Money Shop" },
    },
    { ...recommended, id: "yakornaya", name: "Якорная", partner: null },
  ];

  const view = directoryView([], places, { places: ["anapa"], partners: [] });

  assert.deepEqual(view.places, [
    {
      kind: "place",
      id: "yakornaya",
      name: "Якорная",
      subtitle: "Пляж",
      blurb: "Закат",
      imageUrl: "https://cdn.example/promthep.jpg",
      saved: false,
    },
    {
      kind: "place",
      id: "anapa",
      name: "Анапа",
      subtitle: "Магазин",
      blurb: "",
      imageUrl: "https://cdn.example/kata.jpg",
      saved: true,
    },
  ]);
});

test("home recommendations list every partner, then only unbound Mike picks", () => {
  const partners = [
    {
      id: "p-esim",
      name: "Mike eSIM",
      blurb: "",
      logo_url: "",
      sort_order: 2,
      type: "esim",
      type_label: "eSIM",
    },
    {
      id: "p-money",
      name: "Money Shop",
      blurb: "Обмен на Бали",
      logo_url: "https://cdn.example/logo.png",
      sort_order: 1,
      type: "money_exchange",
      type_label: "Обмен",
    },
  ];
  const places = [
    {
      ...recommended,
      name: "Касса",
      category: "Магазин",
      photo_url: "https://cdn.example/kata.jpg",
      partner: { id: "p-money", name: "Money Shop" },
    },
    { ...recommended, name: "Якорная", partner: null },
    { ...plain, name: "Анапа", partner: null },
  ];

  const view = homeView(partners, places);
  const names = (cards) => cards.map((card) => card.name);

  assert.deepEqual(view.recommendations.partners, [
    {
      id: "p-money",
      name: "Money Shop",
      logoUrl: "https://cdn.example/logo.png",
      type: "money_exchange",
      description: "Обмен на Бали",
    },
    {
      id: "p-esim",
      name: "Mike eSIM",
      logoUrl: "",
      type: "esim",
      description: "eSIM",
    },
  ]);
  assert.deepEqual(names(view.recommendations.places), ["Якорная"]);
  assert.equal(names(view.recommendations.places).includes("Касса"), false);
  assert.equal(names(view.places.places).includes("Касса"), false);
});

test("a partner description prefers the blurb and falls back to the type label", () => {
  const view = homeView(
    [
      {
        id: "p-esim",
        name: "Mike eSIM",
        logo_url: "",
        sort_order: 1,
        type_label: "eSIM",
      },
    ],
    [],
  );

  assert.deepEqual(view.recommendations.partners, [
    { id: "p-esim", name: "Mike eSIM", logoUrl: "", type: "", description: "eSIM" },
  ]);
});

test("a partner with a blank blurb and type label has no description", () => {
  const view = homeView(
    [
      { id: "p-blank", name: "Boomerang", logo_url: "", sort_order: 1, type_label: "" },
      { id: "p-missing", name: "Shore", logo_url: "", sort_order: 2 },
    ],
    [],
  );

  assert.deepEqual(
    view.recommendations.partners.map((partner) => partner.description),
    ["", ""],
  );
});

test("the places row lists every unbound place, including Mike picks", () => {
  const places = [
    { ...plain, name: "Анапа", partner: null },
    {
      ...plain,
      name: "Касса",
      partner: { id: "p-money", name: "Money Shop" },
    },
    { ...recommended, name: "Якорная", partner: null },
  ];

  const view = homeView([], places);
  const names = (cards) => cards.map((card) => card.name);

  assert.deepEqual(names(view.places.places), ["Якорная", "Анапа"]);
  assert.deepEqual(names(view.recommendations.places), ["Якорная"]);
});

test("a partner office exposes its name, photo, badge, and maps link", () => {
  const money = { id: "p-money", name: "Money Shop" };
  const office = {
    ...recommended,
    name: "Касса",
    partner: { id: "p-money", name: "Money Shop" },
  };

  const card = partnerPage(money, [office]).places[0];

  assert.equal(card.name, "Касса");
  assert.equal(card.photoUrl, "https://cdn.example/promthep.jpg");
  assert.equal(card.badge, true);
  assert.equal(card.mapsUrl, "https://maps.example/promthep");
  assert.equal(card.mapsLabel, "Открыть в картах");
});

test("a partner office without a map keeps its name, photo, and badge", () => {
  const money = { id: "p-money", name: "Money Shop" };
  const office = {
    ...plain,
    name: "Стойка",
    maps_url: "",
    partner: { id: "p-money", name: "Money Shop" },
  };

  const card = partnerPage(money, [office]).places[0];

  assert.equal(card.name, "Стойка");
  assert.equal(card.photoUrl, "https://cdn.example/kata.jpg");
  assert.equal(card.badge, false);
  assert.equal(card.mapsUrl, null);
  assert.equal(card.mapsLabel, null);
});

test("a partner page titles its offices only when that partner has places", () => {
  const money = { id: "p-money", name: "Money Shop" };
  const esim = { id: "p-esim", name: "Mike eSIM" };
  const places = [
    { ...plain, name: "Касса", partner: { id: "p-money", name: "Money Shop" } },
    { ...recommended, name: "Якорная", partner: null },
    { ...plain, name: "Стойка", partner: { id: "p-other", name: "Other" } },
  ];

  const withOffices = partnerPage(money, places);
  assert.equal(withOffices.officesTitle, "Офисы партнёра");
  assert.deepEqual(
    withOffices.places.map((card) => card.name),
    ["Касса"],
  );

  const withoutOffices = partnerPage(esim, places);
  assert.equal(withoutOffices.officesTitle, null);
  assert.deepEqual(withoutOffices.places, []);
});

test("a partner profile keeps the blurb and builds one assistant draft", () => {
  const view = partnerProfile({
    name: " Boomerang ",
    type_label: " Аренда транспорта ",
    blurb: "Доставка по всему острову.",
  });

  assert.equal(view.name, "Boomerang");
  assert.equal(view.showCategory, true);
  assert.equal(view.category, "Аренда транспорта");
  assert.equal(view.showBlurb, true);
  assert.equal(view.blurb, "Доставка по всему острову.");
  assert.equal(view.role, "Партнёр Mike AI");
  assert.equal(view.ask.title, "Спросите Майка");
  assert.equal(view.ask.subtitle, "Узнайте больше об этой услуге");
  assert.equal(view.ask.draft, "Расскажи подробнее о партнёре Boomerang");
});

test("a partner profile hides a blank category and description", () => {
  const view = partnerProfile({ name: "Boomerang", type_label: "  ", blurb: " \n" });

  assert.equal(view.showCategory, false);
  assert.equal(view.showBlurb, false);
});

test("a partner offer keeps the tracked url and falls back when the label is blank", () => {
  const tracked = "https://partners.example/r/tok?utm_source=mike&ref=abc#plan";
  const view = partnerOfferView({ url: tracked, label: "  " });

  assert.equal(view.show, true);
  assert.equal(view.url, tracked);
  assert.equal(view.label, "Перейти к партнёру");
  assert.equal(partnerOfferView({ url: tracked, label: "Арендовать транспорт" }).label, "Арендовать транспорт");
});

test("a partner offer without an http destination stays hidden", () => {
  for (const body of [null, {}, { url: "" }, { url: "javascript:alert(1)", label: "Перейти" }, { url: "/r/tok" }]) {
    assert.deepEqual(partnerOfferView(body), { show: false, url: "", label: "" });
  }
});

test("the place screen opens the maps link and keeps the badge", () => {
  const view = placeView(recommended);

  assert.equal(view.mapsUrl, "https://maps.example/promthep");
  assert.equal(view.mapsLabel, "Открыть в картах");
  assert.equal(view.badge, true);
  assert.equal(view.showBlurb, true);
  assert.equal(view.blurb, "Закат");
  assert.equal(view.name, "Якорная");
  assert.equal(view.category, "Пляж");
  assert.equal(view.ask.draft, "Расскажи подробнее о месте Якорная");
  assert.equal(view.ask.title, "Спросите Майка");
  assert.equal(view.ask.subtitle, "Узнайте больше об этом месте");
});

test("the place screen drops an empty description, category, and map", () => {
  const view = placeView({ ...plain, category: "  ", blurb: "  \n", maps_url: "  ", mike_recommends: false });

  assert.equal(view.category, "");
  assert.equal(view.showBlurb, false);
  assert.equal(view.mapsUrl, null);
  assert.equal(view.mapsLabel, null);
  assert.equal(view.badge, false);
  assert.equal(view.ask.draft, "Расскажи подробнее о месте Анапа");
});
