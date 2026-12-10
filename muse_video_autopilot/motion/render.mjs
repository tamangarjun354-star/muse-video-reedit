// Renders one of the skill's HTML motion graphics to PNG frames + an ffconcat list.
//
//   node render.mjs --template map --data data.json --dur 6 --out <dir> [--fps 30] [--w 1920] [--h 1080]
//
// The template (templates/<name>.html) defines window.setup(data) and window.frame(t). This script opens
// it in headless Chrome, calls setup once, then frame(t) for every frame and takes a screenshot. Frames
// that look exactly like the previous one are not written again (a hold is one PNG with a longer
// duration), the same scheme as the Python text graphics, so render.py overlays the list unchanged.
// Prints one JSON line: {"ok": true, "list": ..., "frames": n, "unique": n} or {"ok": false, "error": ...}.
//
// Chrome: CHROME_PATH if set, else Puppeteer's own (installed by `npm install`, kept in
// PUPPETEER_CACHE_DIR, which the skill points at the work folder so it survives restarts).
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const arg = (k, d) => {
  const i = process.argv.indexOf(`--${k}`);
  return i > 0 ? process.argv[i + 1] : d;
};
const out = (o) => console.log(JSON.stringify(o));

async function main() {
  const template = arg("template");
  const dataPath = arg("data");
  const dur = parseFloat(arg("dur", "5"));
  const fps = parseInt(arg("fps", "30"), 10);
  const W = parseInt(arg("w", "1920"), 10), H = parseInt(arg("h", "1080"), 10);
  const outDir = resolve(arg("out"));
  const modules = resolve(arg("modules", join(here, "node_modules")));
  const fonts = resolve(arg("fonts", join(here, "..", "assets", "fonts")));
  if (!template || !dataPath || !arg("out")) throw new Error("need --template --data --out");

  mkdirSync(outDir, { recursive: true });
  const lib = (p) => pathToFileURL(join(modules, p)).href;
  let html = readFileSync(join(here, "templates", `${template}.html`), "utf8");
  html = html
    .replaceAll("{{LIB_D3_ARRAY}}", lib("d3-array/dist/d3-array.min.js"))
    .replaceAll("{{LIB_D3_GEO}}", lib("d3-geo/dist/d3-geo.min.js"))
    .replaceAll("{{LIB_TOPOJSON}}", lib("topojson-client/dist/topojson-client.min.js"))
    .replaceAll("{{FONTS}}", pathToFileURL(fonts).href);
  const page_path = join(outDir, "page.html");
  writeFileSync(page_path, html);

  const data = JSON.parse(readFileSync(dataPath, "utf8"));
  if (template === "map") {   // Natural Earth 1:50m countries (public domain) via world-atlas
    data.world = JSON.parse(readFileSync(join(modules, "world-atlas", "countries-50m.json"), "utf8"));
  }

  // the packages live in the install folder (the work folder on Muse), not next to this script
  const req = createRequire(join(modules, "_resolve.cjs"));
  const pmod = await import(pathToFileURL(req.resolve("puppeteer")).href);
  const puppeteer = pmod.default || pmod;
  const browser = await puppeteer.launch({
    headless: true,
    executablePath: process.env.CHROME_PATH || undefined,
    args: ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--font-render-hinting=none", "--allow-file-access-from-files"],
  });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: W, height: H, deviceScaleFactor: 1 });
    await page.goto(pathToFileURL(page_path).href, { waitUntil: "load" });
    await page.evaluate(() => document.fonts.ready);
    await page.evaluate(async (d) => { await window.setup(d); }, data);
    const n = Math.max(1, Math.round(dur * fps));
    // a design may say when it stops moving (window.SETTLE, s) and that it covers the frame (window.OPAQUE):
    // after SETTLE the last frame is held instead of drawn again; opaque frames are JPEG (much faster)
    const { settle, opaque } = await page.evaluate(() => ({ settle: window.SETTLE, opaque: !!window.OPAQUE }));
    const ext = opaque ? "jpg" : "png";
    const runs = []; // [file, count]
    let last = null, unique = 0;
    for (let i = 0; i < n; i++) {
      if (settle && i / fps > settle + 0.1 && runs.length) { runs[runs.length - 1][1] += 1; continue; }
      await page.evaluate((t) => window.frame(t), i / fps);
      const shot = { type: opaque ? "jpeg" : "png", clip: { x: 0, y: 0, width: W, height: H } };
      if (opaque) shot.quality = 92; else shot.omitBackground = true;
      const buf = await page.screenshot(shot);
      const h = createHash("md5").update(buf).digest("hex");
      if (h === last) { runs[runs.length - 1][1] += 1; continue; }
      const fn = `m${String(unique).padStart(4, "0")}.${ext}`;
      writeFileSync(join(outDir, fn), buf);
      runs.push([fn, 1]);
      last = h;
      unique += 1;
    }
    const lines = ["ffconcat version 1.0"];
    for (const [fn, k] of runs) lines.push(`file '${fn}'`, `duration ${(k / fps).toFixed(6)}`);
    lines.push(`file '${runs[runs.length - 1][0]}'`);
    writeFileSync(join(outDir, "list.ffconcat"), lines.join("\n") + "\n");
    out({ ok: true, list: join(outDir, "list.ffconcat"), frames: n, unique });
  } finally {
    await browser.close();
  }
}

main().catch((e) => { out({ ok: false, error: String((e && e.message) || e).slice(0, 600) }); process.exit(1); });
