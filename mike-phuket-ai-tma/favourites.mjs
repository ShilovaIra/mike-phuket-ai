const SAVE_ERROR = "Не удалось сохранить";

export const SAVED_COPY = {
  title: "Избранное",
  error: "Не удалось загрузить избранное",
  retry: "Повторить",
  emptyTitle: "Ваше путешествие начинается здесь",
  emptyBody:
    "Сохраняйте понравившиеся пляжи, рестораны и полезные сервисы, чтобы не потерять их во время поездки.",
  explore: "Исследовать Пхукет",
  exploreHref: "#home",
  removeLabel: "Убрать из избранного",
  placesTitle: "Места",
  servicesTitle: "Полезные сервисы",
  mapLabel: "На карте",
  detailsLabel: "Подробнее",
  assistantTitle: "Что ещё стоит посетить?",
  assistantSubtitle: "Спросите Майка о новых местах",
  assistantDraft: "Какие интересные места стоит посетить на Пхукете?",
};

const PLACE_ICONS = {
  beach: "beach",
  cafe: "food",
  restaurant: "food",
  bar: "food",
  excursion: "compass",
  sight: "pin",
};

function tmaHeaders(initData) {
  return { Authorization: `tma ${initData}` };
}

export async function openSession({ initData, fetch }) {
  const response = await fetch("/api/tma/session", {
    method: "POST",
    headers: tmaHeaders(initData),
  });
  if (!response.ok) throw new Error("session");
}

export async function loadFavourites({ initData, fetch }) {
  const response = await fetch("/api/tma/favourites", { headers: tmaHeaders(initData) });
  if (!response.ok) throw new Error("favourites");
  return response.json();
}

export async function setSaved({ kind, id, saved, initData, fetch }) {
  const path =
    kind === "partner"
      ? `/api/tma/favourites/partners/${id}`
      : kind === "advertiser"
        ? `/api/tma/favourites/advertisers/${id}`
        : `/api/tma/favourites/${id}`;
  const response = await fetch(path, {
    method: "PUT",
    headers: { ...tmaHeaders(initData), "Content-Type": "application/json" },
    body: JSON.stringify({ saved }),
  });
  if (!response.ok) throw new Error("save");
  const body = await response.json();
  return body.saved;
}

export function heartView({ saved, failed }) {
  return {
    filled: Boolean(saved),
    error: failed ? SAVE_ERROR : "",
  };
}

export function savedCountLabel(count) {
  const n = Math.trunc(Math.abs(Number(count) || 0));
  const mod10 = n % 10;
  const mod100 = n % 100;
  let noun = "сохранённых объектов";
  if (mod10 === 1 && mod100 !== 11) noun = "сохранённый объект";
  else if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) noun = "сохранённых объекта";
  return `${n} ${noun}`;
}

function missingPhoto(url) {
  if (!url || !String(url).trim()) return true;
  const path = String(url).split("?")[0].split("#")[0].toLowerCase();
  return path.endsWith("media/places/placeholder.jpg") || path.endsWith("empty_picture_placeholder.jpg");
}

function imageFit(url) {
  const path = String(url || "").split("?")[0].split("#")[0].toLowerCase();
  if (/\.jpe?g$/.test(path)) return "cover";
  return "contain";
}

function entityKind(item) {
  if (item && item.kind === "partner") return "partner";
  return (item && item.kind) || "place";
}

function placeRow(item) {
  const maps = String(item.maps_url || "").trim();
  const photo = missingPhoto(item.photo_url) ? "" : item.photo_url;
  return {
    group: "place",
    kind: entityKind(item),
    id: item.id,
    name: item.name || "",
    subtitle: item.category || "",
    imageUrl: photo,
    icon: PLACE_ICONS[item.category_slug] || "pin",
    mapsUrl: maps,
    mapsLabel: maps ? SAVED_COPY.mapLabel : "",
    saved: true,
  };
}

function serviceRow(item) {
  const logo = String(item.logo_url || "").trim();
  const advertiser = item.kind === "advertiser";
  return {
    group: "service",
    kind: advertiser ? "advertiser" : "partner",
    id: item.id,
    name: item.name || "",
    subtitle: advertiser ? "" : item.type_label || "",
    imageUrl: logo,
    imageFit: logo ? imageFit(logo) : "",
    detailsLabel: SAVED_COPY.detailsLabel,
    saved: true,
  };
}

export function withoutFavourite(items, target) {
  const id = String(target.id);
  const kind = entityKind(target);
  return (items || []).filter((item) => !(String(item.id) === id && entityKind(item) === kind));
}

export function favouritesView(items) {
  const places = [];
  const services = [];
  for (const item of items || []) {
    if (!item || typeof item !== "object") continue;
    if (item.kind === "partner" || item.kind === "advertiser") services.push(serviceRow(item));
    else places.push(placeRow(item));
  }
  const count = places.length + services.length;
  return {
    empty: count === 0,
    count,
    countLabel: savedCountLabel(count),
    places: { title: SAVED_COPY.placesTitle, count: places.length, rows: places },
    services: { title: SAVED_COPY.servicesTitle, count: services.length, rows: services },
    assistant: {
      title: SAVED_COPY.assistantTitle,
      subtitle: SAVED_COPY.assistantSubtitle,
      draft: SAVED_COPY.assistantDraft,
    },
  };
}

export function savedScreen({ status, items } = {}) {
  if (status === "loading") {
    return { mode: "loading", title: SAVED_COPY.title, showCount: false };
  }
  if (status === "error") {
    return {
      mode: "error",
      title: SAVED_COPY.title,
      showCount: false,
      message: SAVED_COPY.error,
      retry: SAVED_COPY.retry,
    };
  }
  const view = favouritesView(items);
  if (view.empty) {
    return {
      mode: "empty",
      title: SAVED_COPY.title,
      showCount: false,
      emptyTitle: SAVED_COPY.emptyTitle,
      emptyBody: SAVED_COPY.emptyBody,
      explore: SAVED_COPY.explore,
      exploreHref: SAVED_COPY.exploreHref,
    };
  }
  return { mode: "ready", title: SAVED_COPY.title, showCount: true, ...view };
}
