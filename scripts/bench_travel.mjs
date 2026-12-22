// node scripts/bench_travel.mjs BASE_URL [toolkit-directory]
import { createRequire } from "node:module";
import { resolve } from "node:path";
const { chromium } = createRequire(resolve(process.argv[3] || ".", "package.json"))("playwright-core");
import assert from "node:assert/strict";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const enabled of [false, true, true, false, false, true]) {
    const p = await browser.newPage({ viewport: { width: 1280, height: 940 } });
    const errors = [];
    p.on("pageerror", e => errors.push(e.message));
    await p.addInitScript(enabled => {
      if (!enabled) Object.defineProperty(window, "OffscreenCanvas", { value: undefined });
      const proto = CanvasRenderingContext2D.prototype;
      const draw = proto.drawImage;
      window.hits = 0;
      let last;
      proto.drawImage = function (source, ...args) {
        if (source instanceof ImageBitmap && source !== last) window.hits++;
        last = source;
        return draw.call(this, source, ...args);
      };
    }, enabled);
    await p.goto(new URL("?region=baltic&day=2026-12-18", process.argv[2]).href);
    await p.locator("#summary b").waitFor();
    assert.equal(await p.inputValue("#strip :checked"), "2026-12-18");
    assert.equal(await p.inputValue("#region"), "baltic");
    const map = p.locator("#outline");
    await map.scrollIntoViewIfNeeded();
    const r = await map.boundingBox(),
      x = r.x + r.width / 2,
      y = r.y + r.height / 2;
    const shot = async () => {
      await p.waitForTimeout(350);
      return await map.evaluate(c => c.toDataURL());
    };
    const initial = await shot();
    await p.mouse.move(x, y);
    for (let i = 0; i < 5; i++) await p.mouse.wheel(0, -90);
    assert.ok((await shot()) !== initial);
    await p.evaluate(() => {
      window.intervals = [];
      let last;
      function frame() {
        const now = performance.now();
        if (last) intervals.push(now - last);
        last = now;
        if (!window.done) requestAnimationFrame(frame);
      }
      requestAnimationFrame(frame);
    });
    await p.mouse.down();
    for (const fraction of [0.47, -0.47, 0.47, -0.47, 0])
      await p.mouse.move(x + r.width * fraction, y + r.height * fraction * 0.45, { steps: 38 });
    await p.mouse.up();
    console.log(
      enabled ? "Predictive" : "Fallback",
      await p.evaluate(() => {
        window.done = true;
        const a = intervals.sort((a, b) => a - b);
        return {
          frames: a.length,
          p95: a[Math.floor(0.95 * a.length)],
          max: a.at(-1),
          over60HzBudget: a.filter(i => i > 1000/60).length,
          over25: a.filter(i => i > 25).length,
          hits: window.hits,
        };
      })
    );
    assert.equal(await p.evaluate(() => window.hits > 0), enabled);
    const pixels = () => map.evaluate(c => {
      const copy = document.createElement("canvas");
      copy.width = c.width;
      copy.height = c.height;
      const ctx = copy.getContext("2d");
      ctx.drawImage(c, 0, 0);
      return Array.from(ctx.getImageData(0, 0, c.width, c.height).data.filter((_, i) => i % 101 === 0));
    });
    const normal = await shot();
    const before = await pixels();
    await p.check("#compare");
    assert.ok(normal !== (await shot()));
    await p.uncheck("#compare");
    const recomputed = await shot();
    const after = await pixels();
    // Allow edge antialiasing differences from the subpixel crop.
    const changed = before.filter((v, i) => Math.abs(v - after[i]) > 40).length / before.length;
    assert.ok(changed < 0.03, "pixel drift " + changed);
    await p.check("#compare");
    await p.uncheck("#compare");
    assert.ok(recomputed === (await shot()));
    await p.click("#home");
    assert.ok(initial === (await shot()));
    // Zoom far enough to travel past the padding even with center clamping.
    await p.mouse.move(x, y);
    for (let j = 0; j < 5; j++) await p.mouse.wheel(0, -90);
    await p.waitForTimeout(350);
    await p.mouse.down();
    await p.mouse.move(x + 120, y);
    await p.mouse.up();
    await p.click("#strip label:has([value='2026-12-17'])");
    await p.locator("#summary b").waitFor();
    // Jump straight into the old prediction after the date change. A stale
    // result would now be drawn before any new prediction could replace it.
    await p.waitForTimeout(350);
    await p.mouse.move(x - 180, y);
    await p.mouse.down();
    await p.mouse.move(x + 180, y);
    await p.mouse.up();
    const other = await shot();
    assert.notEqual(await p.inputValue("#strip :checked"), "2026-12-18");
    await p.check("#compare");
    await p.uncheck("#compare");
    assert.ok(other === (await shot()));
    assert.deepEqual(errors, []);
    await p.close();
  }
} finally {
  await browser.close();
}
