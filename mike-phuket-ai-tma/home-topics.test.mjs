import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

function homeTopics(html) {
  const start = html.indexOf('<nav class="topic-grid"');
  const end = html.indexOf("</nav>", start);
  const grid = html.slice(start, end);
  return [...grid.matchAll(/<a class="topic-tile" href="([^"]+)"([^>]*)>([\s\S]*?)<\/a>/g)].map(
    (match) => {
      const opener = /data-opener="([^"]+)"/.exec(match[2]);
      const label = match[3]
        .replace(/<[^>]+>/g, "")
        .replace(/&shy;/g, "")
        .replace(/\s+/g, " ")
        .trim();
      return { href: match[1], opener: opener ? opener[1] : "", label };
    },
  );
}

function rule(css, selector) {
  const start = css.indexOf(`\n${selector} {`);
  assert.notEqual(start, -1, `${selector} is missing`);
  return css.slice(start, css.indexOf("}", start));
}

test("the home category grid is four equal columns with a 58px circle", () => {
  const css = readFileSync(new URL("./styles.css", import.meta.url), "utf8");
  const grid = rule(css, ".topic-grid");
  assert.match(grid, /grid-template-columns:\s*repeat\(4,\s*1fr\)/);
  assert.match(grid, /column-gap:\s*12px/);
  assert.match(grid, /row-gap:\s*16px/);
  const art = rule(css, ".topic-art");
  assert.match(art, /width:\s*58px/);
  assert.match(art, /height:\s*58px/);
});

test("home sections use the trip title and the short action", () => {
  const html = readFileSync(new URL("./index.html", import.meta.url), "utf8");
  const homeStart = html.indexOf('id="home"');
  const homeEnd = html.indexOf('id="recommendations"');
  const home = html.slice(homeStart, homeEnd);

  assert.match(home, /<h2>Полезно в поездке<\/h2>/);
  assert.match(home, /<h2>Места<\/h2>/);
  assert.doesNotMatch(home, /Смотреть все/);
  assert.doesNotMatch(home, /Рекомендации для вас/);
  assert.equal([...home.matchAll(/>Все</g)].length, 2);
});

test("the home grid keeps the eight category destinations in order", () => {
  const html = readFileSync(new URL("./index.html", import.meta.url), "utf8");

  assert.deepEqual(homeTopics(html), [
    { href: "#beaches", opener: "", label: "Пляжи" },
    { href: "#food", opener: "", label: "Еда" },
    { href: "#excursions", opener: "", label: "Экскурсии" },
    { href: "#exchange", opener: "", label: "Обмен" },
    { href: "#transport", opener: "", label: "Транспорт" },
    { href: "#chat", opener: "property", label: "Жильё" },
    { href: "#esim", opener: "", label: "eSIM" },
    { href: "#chat", opener: "other", label: "Другое" },
  ]);
});
