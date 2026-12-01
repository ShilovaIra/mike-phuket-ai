import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = dirname(fileURLToPath(import.meta.url));

function chromePath() {
  const candidates = [
    process.env.CHROME_PATH,
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome",
    "chromium",
  ].filter(Boolean);
  return candidates[0];
}

function partnerHtml() {
  const html = readFileSync(new URL("./index.html", import.meta.url), "utf8");
  return html.slice(html.indexOf('id="partner"'), html.indexOf('id="route"'));
}

test("the partner page is a compact profile with one referral action", () => {
  const partner = partnerHtml();
  const order = [
    "partner-hero",
    "partner-identity",
    "data-partner-logo",
    "О сервисе",
    "data-partner-offer",
    "Вы перейдёте на ресурс партнёра",
    "data-partner-ask",
    "Спросите Майка",
    "Узнайте больше об этой услуге",
    "data-partner-disclosure",
    "Ссылка является партнёрской.",
    "data-offices",
  ];
  let at = -1;
  for (const marker of order) {
    const next = partner.indexOf(marker);
    assert.ok(next > at, marker);
    at = next;
  }
  assert.equal(partner.includes('class="tabs'), false);
  assert.equal(partner.includes("вознаграждение"), false);
  assert.equal(partner.includes("Партнёр Mike AI"), true);
  assert.match(partner, /data-partner-offer-block hidden/);
  assert.match(partner, /data-partner-disclosure hidden/);
  assert.match(partner, /data-partner-about hidden/);
});

test("the partner logo is an 84px tile, not a full-width cover", () => {
  const css = readFileSync(new URL("./styles.css", import.meta.url), "utf8");
  const logo = css.slice(css.indexOf(".partner-logo {"), css.indexOf("}", css.indexOf(".partner-logo {")));
  assert.match(logo, /width:\s*84px/);
  assert.match(logo, /height:\s*84px/);
  assert.doesNotMatch(css, /\.partner-logo\s*\{[^}]*height:\s*248px/);

  const dir = mkdtempSync(join(tmpdir(), "partner-page-"));
  const page = join(dir, "page.html");
  const mark =
    "data:image/svg+xml," +
    encodeURIComponent(
      '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200"><rect width="200" height="200" fill="white"/><circle cx="100" cy="100" r="80" fill="%232f7cf6"/></svg>',
    );
  writeFileSync(
    page,
    `<!doctype html>
<link rel="stylesheet" href="${pathToFileURL(join(root, "styles.css")).href}">
<article class="partner" style="width:390px">
  <div class="partner-main">
    <div class="partner-identity">
      <div class="partner-logo" id="logo"><img id="mark" alt="" src="${mark}"></div>
      <div class="partner-identity-copy"><h1>Boomerang car and bike rental</h1></div>
    </div>
  </div>
</article>
<script>
  addEventListener("load", () => {
    const logoEl = document.getElementById("logo");
    const box = logoEl.getBoundingClientRect();
    const img = document.getElementById("mark");
    const imgStyle = getComputedStyle(img);
    document.documentElement.dataset.metrics = JSON.stringify({
      boxW: box.width,
      boxH: box.height,
      pageW: document.querySelector(".partner").getBoundingClientRect().width,
      pad: imgStyle.paddingTop,
      fit: imgStyle.objectFit,
    });
  });
</script>
`,
  );

  const result = spawnSync(
    chromePath(),
    [
      "--headless=new",
      "--disable-gpu",
      "--no-first-run",
      "--window-size=390,844",
      "--virtual-time-budget=2000",
      "--dump-dom",
      pathToFileURL(page).href,
    ],
    { encoding: "utf8" },
  );

  assert.equal(result.status, 0, result.stderr);
  const match = result.stdout.match(/data-metrics="([^"]*)"/);
  assert.ok(match, result.stdout);
  const metrics = JSON.parse(match[1].replaceAll("&quot;", '"'));

  assert.ok(Math.abs(metrics.boxW - 84) < 1, JSON.stringify(metrics));
  assert.ok(Math.abs(metrics.boxH - 84) < 1, JSON.stringify(metrics));
  assert.ok(metrics.boxW < metrics.pageW - 32, JSON.stringify(metrics));
  assert.equal(metrics.pad, "8px");
  assert.equal(metrics.fit, "contain");
});
