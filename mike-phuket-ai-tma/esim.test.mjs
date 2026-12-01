import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  esimDestination,
  loadOffer,
  partnerHash,
  offerPlan,
  offerResult,
  offerUrl,
  openTrackedUrl,
} from "./esim.mjs";

test("the first active esim partner in catalog order is the destination", () => {
  assert.equal(
    esimDestination([
      { id: "late", type: "esim", name: "Альфа", sort_order: 20 },
      { id: "trip", type: "excursions", name: "Остров", sort_order: 1 },
      { id: "early", type: "esim", name: "Ян", sort_order: 10 },
      { id: "off", type: "esim", name: "Майк", sort_order: 0, is_active: false },
    ]),
    "early",
  );
});

test("equal sort order breaks the tie by name", () => {
  assert.equal(
    esimDestination([
      { id: "b", type: "esim", name: "Бета", sort_order: 5 },
      { id: "a", type: "esim", name: "Альфа", sort_order: 5 },
    ]),
    "a",
  );
});

test("an esim partner opens the landing page and any other partner opens the partner screen", () => {
  assert.equal(partnerHash({ id: "esim", type: "esim" }), "#esim");
  assert.equal(partnerHash({ id: "trip", type: "excursions" }), "#partner");
  assert.equal(partnerHash(null), "#partner");
});

test("another category and an empty list have no esim destination", () => {
  assert.equal(esimDestination([{ id: "x", type: "excursions", name: "Тур", sort_order: 1 }]), null);
  assert.equal(esimDestination([]), null);
});

test("a ready offer is reused, an in-flight offer is not repeated, and a miss can be requested again", () => {
  const ready = { partnerId: "p", url: "https://partners.example/r/1", loading: false };
  assert.deepEqual(offerPlan(ready, "p"), { state: ready, request: false, url: ready.url });

  const loading = { partnerId: "p", url: "", loading: true };
  assert.equal(offerPlan(loading, "p").request, false);

  const missed = { partnerId: "p", url: "", loading: false };
  const again = offerPlan(missed, "p");
  assert.equal(again.request, true);
  assert.deepEqual(again.state, { partnerId: "p", url: "", loading: true });

  assert.equal(offerPlan(ready, null).request, false);
});

test("a stale offer result does not replace the visit now on screen", () => {
  const left = { partnerId: null, url: "", loading: false };
  assert.deepEqual(offerResult(left, "p", "https://t.me/Mike_esim_bot"), left);

  const loading = { partnerId: "p", url: "", loading: true };
  assert.deepEqual(offerResult(loading, "p", "https://t.me/Mike_esim_bot"), {
    partnerId: "p",
    url: "https://t.me/Mike_esim_bot",
    loading: false,
  });
  assert.deepEqual(offerResult(loading, "p", ""), {
    partnerId: "p",
    url: "",
    loading: false,
  });
});

test("the offer payload keeps the tracked url and drops a blank one", () => {
  assert.equal(
    offerUrl({ url: " https://partners.example/r/abc ", label: "Купить eSIM" }),
    "https://partners.example/r/abc",
  );
  assert.equal(offerUrl({ label: "Купить eSIM" }), "");
});

test("a telegram destination uses openTelegramLink and a tracked https link uses openLink", () => {
  const calls = [];
  const telegram = {
    openTelegramLink(url) {
      calls.push(["tg", url]);
    },
    openLink(url) {
      calls.push(["web", url]);
    },
  };
  assert.equal(openTrackedUrl("https://t.me/Mike_esim_bot", telegram), "telegram");
  assert.equal(openTrackedUrl("https://partners.example/r/abc", telegram), "link");
  assert.equal(openTrackedUrl("", telegram), "stay");
  assert.equal(openTrackedUrl("https://partners.example/r/abc", null), "window");
  assert.deepEqual(calls, [
    ["tg", "https://t.me/Mike_esim_bot"],
    ["web", "https://partners.example/r/abc"],
  ]);
});

test("the offer request is the existing tracked partner endpoint", async () => {
  let called = null;
  const url = await loadOffer({
    partnerId: "partner-1",
    initData: "signed",
    fetch(path, options) {
      called = { path, options };
      return Promise.resolve({
        ok: true,
        json() {
          return Promise.resolve({ url: "https://partners.example/r/abc", label: "Купить eSIM" });
        },
      });
    },
  });
  assert.equal(url, "https://partners.example/r/abc");
  assert.equal(called.path, "/api/tma/partners/partner-1/offer");
  assert.equal(called.options.method, "POST");
  assert.equal(called.options.headers.Authorization, "tma signed");
});

test("the esim screen is a product page and the shared category list stays in the markup", () => {
  const html = readFileSync(new URL("./index.html", import.meta.url), "utf8");
  const topic = html.slice(html.indexOf('id="topic"'), html.indexOf('id="voice"'));
  assert.match(topic, /data-esim hidden/);
  assert.match(topic, /На главную/);
  assert.match(topic, /Интернет в Таиланде/);
  assert.match(topic, /Оставайтесь на связи с Mike eSIM/);
  assert.match(topic, /Без физической SIM/);
  assert.match(topic, /Для путешествий/);
  assert.match(topic, /Через Telegram/);
  assert.match(topic, /Всегда на связи/);
  assert.match(topic, /Выбрать тариф eSIM/);
  assert.match(topic, /Вы перейдёте в Telegram-бот Mike eSIM/);
  assert.match(topic, /Как это работает/);
  assert.match(topic, /Выберите тариф/);
  assert.match(topic, /Установите eSIM/);
  assert.match(topic, /Подключитесь к сети/);
  assert.match(topic, /Остались вопросы\?/);
  assert.match(topic, /Спросить Майка/);
  assert.match(topic, /href="#chat"/);
  assert.doesNotMatch(topic, /data-opener/);
  assert.match(topic, /data-esim-offer/);
  assert.match(topic, /data-directory="topic"/);
  assert.match(topic, /data-topic-title/);
  assert.match(topic, /Спросите Майка о Пхукете/);

  const beaches = html.slice(html.indexOf('href="#beaches"'), html.indexOf('href="#food"'));
  assert.match(beaches, /href="#beaches"/);
  assert.doesNotMatch(beaches, /Выбрать тариф eSIM/);
});
