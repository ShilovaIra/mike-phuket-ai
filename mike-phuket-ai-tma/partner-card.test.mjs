import assert from "node:assert/strict";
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

test("home cards stay compact, equal, and inside the row", () => {
  const dir = mkdtempSync(join(tmpdir(), "partner-card-"));
  const page = join(dir, "page.html");
  const logo =
    "data:image/svg+xml," +
    encodeURIComponent(
      '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="80"><rect width="200" height="80" fill="%232f7cf6"/></svg>',
    );
  const photo =
    "data:image/svg+xml," +
    encodeURIComponent(
      '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="160"><rect width="200" height="160" fill="%233aa0c4"/></svg>',
    );
  writeFileSync(
    page,
    `<!doctype html>
<link rel="stylesheet" href="${pathToFileURL(join(root, "styles.css")).href}">
<div id="frame" style="width:320px">
  <div class="rec-row" id="partners">
    <a class="partner-tile" id="card" href="#partner">
      <span class="partner-mark" id="mark"><img id="logo" alt="" src="${logo}"></span>
      <span class="partner-go" aria-hidden="true"></span>
      <span class="rec-title">Boomerang</span>
      <span class="rec-meta">Аренда авто и байков</span>
    </a>
    <a class="partner-tile" id="fallback" href="#partner">
      <span class="partner-mark">Б</span>
      <span class="rec-title">Длинное название партнёра которое должно перенестись</span>
    </a>
    <a class="partner-tile" href="#partner"><span class="partner-mark">М</span><span class="rec-title">Mike eSIM</span></a>
  </div>
  <div class="rec-row" id="places">
    <a class="rec" id="place" href="#place">
      <span class="thumb" id="thumb"><img class="thumb-photo" alt="" src="${photo}"></span>
      <span class="place-copy"><span class="rec-title">Най Харн</span><span class="rec-meta">Пляж</span></span>
    </a>
    <a class="rec" href="#place">
      <span class="thumb"></span>
      <span class="place-copy"><span class="rec-title">Surf Point</span><span class="rec-meta">Кафе</span></span>
    </a>
  </div>
</div>
<script>
  addEventListener("load", () => {
    const frame = document.getElementById("frame").getBoundingClientRect();
    const row = document.getElementById("partners");
    const card = document.getElementById("card").getBoundingClientRect();
    const markEl = document.getElementById("mark");
    const mark = markEl.getBoundingClientRect();
    const img = document.getElementById("logo").getBoundingClientRect();
    const logoStyle = getComputedStyle(document.getElementById("logo"));
    const markStyle = getComputedStyle(markEl);
    const cardStyle = getComputedStyle(document.getElementById("card"));
    const thumb = document.getElementById("thumb").getBoundingClientRect();
    const place = document.getElementById("place").getBoundingClientRect();
    document.documentElement.dataset.metrics = JSON.stringify({
      frameW: frame.width,
      rowClient: row.clientWidth,
      rowScroll: row.scrollWidth,
      cardW: card.width,
      cardH: card.height,
      markW: mark.width,
      markH: mark.height,
      imgW: img.width,
      imgH: img.height,
      fit: logoStyle.objectFit,
      markBg: markStyle.backgroundColor,
      cardBg: cardStyle.backgroundColor,
      radius: cardStyle.borderRadius,
      thumbW: thumb.width,
      thumbH: thumb.height,
      placeW: place.width,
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

  assert.equal(metrics.frameW, 320);
  assert.ok(metrics.rowScroll > metrics.rowClient, `next card is not previewed: ${JSON.stringify(metrics)}`);
  assert.ok(metrics.cardW < metrics.rowClient, `card is wider than the row: ${JSON.stringify(metrics)}`);
  assert.ok(
    Math.abs(metrics.cardW / (metrics.rowClient - 32) - 0.44) < 0.04,
    `card should be about 44% of the content width: ${JSON.stringify(metrics)}`,
  );
  assert.ok(metrics.cardH >= 128, `partner card is shorter than 128px: ${JSON.stringify(metrics)}`);
  assert.ok(Math.abs(metrics.markW - 44) < 1 && Math.abs(metrics.markH - 44) < 1, JSON.stringify(metrics));
  assert.equal(metrics.fit, "contain");
  assert.equal(metrics.markBg, "rgb(244, 247, 251)");
  assert.equal(metrics.cardBg, "rgb(255, 255, 255)");
  assert.equal(metrics.radius, "16px");
  assert.ok(metrics.imgW < metrics.markW && metrics.imgH <= metrics.markH, JSON.stringify(metrics));
  assert.ok(
    Math.abs(metrics.thumbW / metrics.thumbH - 5 / 4) < 0.05,
    `place photo should be 5:4: ${JSON.stringify(metrics)}`,
  );
  assert.ok(Math.abs(metrics.placeW - metrics.cardW) < 1, `place and partner cards differ: ${JSON.stringify(metrics)}`);
});
