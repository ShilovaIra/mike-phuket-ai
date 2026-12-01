export const EMPTY_PHOTO = "./assets/empty_picture_placeholder.jpg";
const MAPS_LABEL = "Открыть в картах";

function photoUrl(url) {
  if (!url || url.endsWith("media/places/placeholder.jpg")) return EMPTY_PHOTO;
  return url;
}

function placeCard(place) {
  return {
    name: place.name,
    category: place.category,
    photoUrl: photoUrl(place.photo_url),
    badge: place.mike_recommends,
  };
}

function officeCard(place) {
  const mapsUrl = place.maps_url || null;
  return {
    ...placeCard(place),
    mapsUrl,
    mapsLabel: mapsUrl ? MAPS_LABEL : null,
  };
}

export function catalogView(places) {
  return {
    empty: places.length === 0,
    cards: places.map(placeCard),
  };
}

function byRecommendThenName(a, b) {
  if (a.badge !== b.badge) return a.badge ? -1 : 1;
  return a.name < b.name ? -1 : a.name > b.name ? 1 : 0;
}

export function directoryView(partners, places, saved) {
  const savedPlaces = new Set(saved.places);
  const savedPartners = new Set(saved.partners);
  const listed = [...partners].sort(
    (a, b) =>
      a.sort_order - b.sort_order || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0),
  );
  const partnerRows = listed.map((partner) => ({
    kind: "partner",
    id: partner.id,
    name: partner.name,
    subtitle: partner.type_label || "",
    blurb: partner.blurb || "",
    imageUrl: partner.logo_url || "",
    saved: savedPartners.has(partner.id),
  }));
  const unbound = places
    .filter((place) => !place.partner)
    .sort((a, b) => {
      if (a.mike_recommends !== b.mike_recommends) return a.mike_recommends ? -1 : 1;
      return a.name < b.name ? -1 : a.name > b.name ? 1 : 0;
    });
  const placeRow = (place) => ({
    kind: "place",
    id: place.id,
    name: place.name,
    subtitle: place.category,
    blurb: place.blurb || "",
    imageUrl: photoUrl(place.photo_url),
    saved: savedPlaces.has(place.id),
  });
  return {
    recommendations: [
      ...partnerRows,
      ...unbound.filter((place) => place.mike_recommends).map(placeRow),
    ],
    places: unbound.map(placeRow),
  };
}

function partnerDescription(partner) {
  const blurb = (partner.blurb || "").trim();
  if (blurb) return blurb;
  return (partner.type_label || "").trim();
}

export function homeView(partners, places) {
  const listed = [...partners].sort(
    (a, b) =>
      a.sort_order - b.sort_order || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0),
  );
  return {
    recommendations: {
      partners: listed.map((partner) => ({
        id: partner.id,
        name: partner.name,
        logoUrl: partner.logo_url || "",
        type: partner.type || "",
        description: partnerDescription(partner),
      })),
      places: places
        .filter((place) => !place.partner && place.mike_recommends)
        .map(placeCard)
        .sort(byRecommendThenName),
    },
    places: {
      places: places
        .filter((place) => !place.partner)
        .map(placeCard)
        .sort(byRecommendThenName),
    },
  };
}

export function partnerProfile(partner) {
  const name = (partner.name || "").trim();
  const category = (partner.type_label || "").trim();
  const blurb = partner.blurb || "";
  return {
    name,
    category,
    showCategory: category.length > 0,
    blurb,
    showBlurb: blurb.trim().length > 0,
    role: "Партнёр Mike AI",
    ask: {
      title: "Спросите Майка",
      subtitle: "Узнайте больше об этой услуге",
      draft: `Расскажи подробнее о партнёре ${name}`,
    },
  };
}

export function partnerOfferView(body) {
  const url = body && typeof body.url === "string" ? body.url.trim() : "";
  let show = false;
  try {
    const parsed = new URL(url);
    show = parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    show = false;
  }
  if (!show) return { show: false, url: "", label: "" };
  const label = body && typeof body.label === "string" ? body.label.trim() : "";
  return {
    show: true,
    url,
    label: label || "Перейти к партнёру",
  };
}

export function partnerPage(partner, places) {
  const offices = places
    .filter((place) => place.partner && place.partner.id === partner.id)
    .map(officeCard)
    .sort(byRecommendThenName);
  if (offices.length === 0) return { officesTitle: null, places: [] };
  return { officesTitle: "Офисы партнёра", places: offices };
}

export function placeView(place) {
  const name = place.name || "";
  const category = (place.category || "").trim();
  const blurb = place.blurb || "";
  const mapsUrl = String(place.maps_url || "").trim();
  return {
    name,
    category,
    blurb,
    showBlurb: blurb.trim().length > 0,
    photoUrl: photoUrl(place.photo_url),
    badge: Boolean(place.mike_recommends),
    mapsUrl: mapsUrl || null,
    mapsLabel: mapsUrl ? MAPS_LABEL : null,
    ask: {
      title: "Спросите Майка",
      subtitle: "Узнайте больше об этом месте",
      draft: `Расскажи подробнее о месте ${name}`,
    },
  };
}
