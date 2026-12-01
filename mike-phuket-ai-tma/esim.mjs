export const ESIM_TOPIC_ID = "esim";

function byName(a, b) {
  return a.name < b.name ? -1 : a.name > b.name ? 1 : 0;
}

export function partnerHash(partner) {
  return partner && partner.type === ESIM_TOPIC_ID ? "#esim" : "#partner";
}

export function esimDestination(partners) {
  const rows = (partners || [])
    .filter((partner) => partner && partner.type === "esim" && partner.is_active !== false && partner.id)
    .slice()
    .sort((a, b) => (Number(a.sort_order) || 0) - (Number(b.sort_order) || 0) || byName(a, b));
  return rows[0] ? rows[0].id : null;
}

export function offerPlan(state, partnerId) {
  if (!partnerId) return { state, request: false, url: "" };
  if (state.partnerId === partnerId && state.url) return { state, request: false, url: state.url };
  if (state.partnerId === partnerId && state.loading) return { state, request: false, url: "" };
  return {
    state: { partnerId, url: "", loading: true },
    request: true,
    url: "",
  };
}

export function offerResult(state, partnerId, url) {
  if (state.partnerId !== partnerId || !state.loading) return state;
  return { partnerId, url: url || "", loading: false };
}

export function offerUrl(body) {
  const url = body && typeof body.url === "string" ? body.url.trim() : "";
  return url;
}

export function isTelegramLink(url) {
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "tg:") return true;
    return parsed.hostname === "t.me" || parsed.hostname === "telegram.me";
  } catch {
    return false;
  }
}

export function openTrackedUrl(url, telegram) {
  if (!url) return "stay";
  if (isTelegramLink(url) && telegram && typeof telegram.openTelegramLink === "function") {
    telegram.openTelegramLink(url);
    return "telegram";
  }
  if (telegram && typeof telegram.openLink === "function") {
    telegram.openLink(url);
    return "link";
  }
  return "window";
}

export async function loadOffer({ partnerId, initData, fetch }) {
  const response = await fetch(`/api/tma/partners/${partnerId}/offer`, {
    method: "POST",
    headers: { Authorization: `tma ${initData}` },
  });
  if (!response.ok) throw new Error("offer");
  return offerUrl(await response.json());
}
