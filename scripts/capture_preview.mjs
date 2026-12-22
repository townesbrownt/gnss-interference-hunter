// Serve site/ on loopback first. The optional second argument is a folder with playwright-core installed.
import { createRequire } from "node:module";
import { resolve } from "node:path";

const base = new URL(process.argv[2] || "http://127.0.0.1:8000/");
if (base.hostname !== "127.0.0.1" || base.protocol !== "http:") throw Error("Use a loopback server");
const require = createRequire(resolve(process.argv[3] || ".", "package.json"));
const { chromium } = require("playwright-core");
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const p = await browser.newPage({ viewport: { width: 1280, height: 940 }, reducedMotion: "reduce" });
  await p.route("**/*", r => r.request().url().startsWith(base.href) ? r.continue() : r.abort());
  await p.goto(new URL("index.html?region=baltic&day=2026-12-13", base).href);
  await p.waitForFunction(() => !!document.querySelector("#summary b") && document.querySelector("#strip :checked").value === "2026-12-13");
  await p.evaluate(async () => {
    await document.fonts.ready;
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
  });
  await p.screenshot({ path: "docs/atlas.png", clip: { x: 0, y: 0, width: 1280, height: 850 } });
} finally {
  await browser.close();
}
