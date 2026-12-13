// Draws the pictures of the start gallery (web/public/gallery/<product>.jpg) with the app's own 3D view.
// Run it after a change to how a product looks by default:
//   uv run fc serve            (with the web app built)
//   node scripts/render_gallery.js [http://127.0.0.1:8000]
// Needs Playwright with Chromium (npx playwright install chromium); it is not a dependency of the web app.
const { chromium } = require("playwright");
const path = require("path");

const base = process.argv[2] || "http://127.0.0.1:8000";
const out = path.join(__dirname, "..", "web", "public", "gallery");
const hash = (spec) => "#d=" + Buffer.from(JSON.stringify(spec)).toString("base64url");
// only the piece on the stage: no chat, tools, labels or summary
const HIDE = `.chat,.topbar,.stage-tools,.stage-cams,.stage-summary,.stage-hint,.labels,.presence,.stage-alert
  {display:none !important}.main{grid-template-columns:1fr !important}`;

(async () => {
  const browser = await chromium.launch({ args: ["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
  const page = await (await browser.newContext({ viewport: { width: 800, height: 600 }, deviceScaleFactor: 1 })).newPage();
  const catalog = await (await fetch(base + "/api/catalog")).json();
  for (const product of catalog.products) {
    if (!product.start) continue;
    await page.goto(base + "/" + hash({ option: product.start.option }));
    await page.reload();
    await page.waitForSelector(".stage canvas");
    await page.addStyleTag({ content: HIDE });
    await page.waitForTimeout(2500);
    await page.evaluate(() => {
      for (const title of ["Dimensions", "Matching seat height", "Matching table height"]) {
        const el = document.querySelector(`button[title="${title}"]`);
        if (el && el.getAttribute("aria-pressed") === "true") el.click();
      }
      document.querySelector('button[title="Fit to view"]').click();
    });
    await page.waitForTimeout(3000);
    await page.locator(".stage").screenshot({ path: path.join(out, `${product.id}.jpg`), type: "jpeg", quality: 84 });
    console.log(product.id);
  }
  await browser.close();
})();
