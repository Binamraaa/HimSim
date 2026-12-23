// Screenshots, link-preview card and demo video of the student website, for the README and for sharing.
//
//   npm install --prefix scripts/media puppeteer-core      (once; uses the installed Chrome, no download)
//   node scripts/media/capture.mjs [site-url]              (default: the published site)
//
// Writes docs/images/{meet-history,future,trust}.png, web/static/social-card.png (from card.html) and
// dist/linkedin/demo.webm. Then, with ffmpeg:
//   ffmpeg -i dist/linkedin/demo.webm -c:v libx264 -pix_fmt yuv420p -crf 22 -r 30 -movflags +faststart dist/linkedin/himsim-demo.mp4
//   ffmpeg -ss 17.5 -t 16 -i dist/linkedin/himsim-demo.mp4 -vf "fps=8,scale=800:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle" docs/images/demo.gif
// Every number in these images comes from the site itself; re-run after any model change that moves them.
import fs from "fs";
import path from "path";
import { fileURLToPath, pathToFileURL } from "url";
import puppeteer from "puppeteer-core";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const URL = process.argv[2] || "https://himsim.binamrabhusal.com.np/";
const CHROME = process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe";
const IMG = path.join(ROOT, "docs", "images");
const OUT = path.join(ROOT, "dist", "linkedin");
fs.mkdirSync(IMG, { recursive: true });
fs.mkdirSync(OUT, { recursive: true });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const browser = await puppeteer.launch({ executablePath: CHROME, headless: "new" });
const page = await browser.newPage();
await page.evaluateOnNewDocument(() => {
  localStorage.setItem("himsim.tour.seen", "true"); // no welcome tour
  localStorage.setItem("himsim.tips", "false");     // no hover tips
});
await page.setViewport({ width: 1280, height: 800, deviceScaleFactor: 1.5 });
await page.goto(URL, { waitUntil: "domcontentloaded" });
await page.waitForFunction(() => document.querySelector("#past-volume.js-plotly-plot") && document.querySelector("#past-3d canvas"), { timeout: 60000 });
await sleep(2500);

async function clip(fromSel, toSel, file) {
  // jump, not a smooth scroll: the 3D view only draws while it is on screen
  await page.$eval(fromSel, (e) => window.scrollTo({ top: e.getBoundingClientRect().top + window.scrollY - 90, behavior: "instant" }));
  await sleep(2500);
  const a = await (await page.$(fromSel)).boundingBox();
  const b = await (await page.$(toSel)).boundingBox();
  const top = await page.evaluate(() => window.scrollY); // boxes are measured from the window, clips from the page top
  await page.screenshot({ path: path.join(IMG, file), captureBeyondViewport: true,
    clip: { x: Math.max(0, a.x - 12), y: top + a.y - 12, width: a.width + 24, height: b.y + b.height - a.y + 24 } });
}
await clip("#page-meet .grid-3-2", "#page-meet .grid-3-2", "meet-history.png");
await page.evaluate(() => (location.hash = "future"));
await sleep(10000);
await clip("#page-future .future-layout", "#page-future .future-layout", "future.png");
await page.evaluate(() => (location.hash = "trust"));
await sleep(4000);
await clip("#trust-score", "#trust-table", "trust.png");

// Demo video: the history replay, five climate ideas, the reality check. Mission pop-ups hidden.
await page.setViewport({ width: 1280, height: 800, deviceScaleFactor: 1 });
await page.addStyleTag({ content: ".discovery,.missions,.guide-pop{display:none!important}" });
await page.evaluate(() => { location.hash = "meet"; window.scrollTo(0, 0); });
await sleep(1500);
const glide = (sel) => page.evaluate(async (sel) => {
  const y1 = document.querySelector(sel).getBoundingClientRect().top + window.scrollY - 76, y0 = window.scrollY;
  for (let i = 1; i <= 40; i++) {
    window.scrollTo(0, y0 + ((y1 - y0) * (1 - Math.cos((Math.PI * i) / 40))) / 2);
    await new Promise((r) => setTimeout(r, 25));
  }
}, sel);
const rec = await page.screencast({ path: path.join(OUT, "demo.webm") }); // needs ffmpeg on PATH
await sleep(2500);
await glide("#page-meet .grid-3-2");
await sleep(800);
await page.evaluate(() => document.querySelector("#past-3d .g3d-play").click());
await sleep(9500);
await page.evaluate(() => { location.hash = "future"; window.scrollTo(0, 0); });
await sleep(1500);
await glide("#page-future .future-layout");
await sleep(1000);
for (const name of ["Today's climate continues", "+1.5 °C by 2100", "+4 °C by 2100", "Cooler", "+2 °C by 2100"]) {
  await page.evaluate((n) => [...document.querySelectorAll("#presets .chip")].find((c) => c.dataset.name === n)?.click(), name);
  await sleep(3000);
}
await page.evaluate(() => { location.hash = "trust"; window.scrollTo(0, 0); });
await sleep(3500);
await glide("#trust-score");
await sleep(3000);
await rec.stop();

// Link-preview card
await page.setViewport({ width: 1200, height: 627, deviceScaleFactor: 1 });
await page.goto(pathToFileURL(path.join(ROOT, "scripts", "media", "card.html")).href, { waitUntil: "load" });
await sleep(500);
await page.screenshot({ path: path.join(ROOT, "web", "static", "social-card.png") });
await browser.close();
console.log("done: docs/images, web/static/social-card.png, dist/linkedin/demo.webm");
