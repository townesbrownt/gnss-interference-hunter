// Browser benchmark. Serve site/ locally, then node scripts/bench_pan.mjs BASE_URL [toolkit-directory].
import { createRequire } from "node:module";
import { resolve } from "node:path";
const { chromium } = createRequire(resolve(process.argv[3] || ".", "package.json"))("playwright-core");
const base = process.argv[2] || "http://127.0.0.1:8000/";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const [width, height, dpr] of [
    [1280, 940, 1],
    [390, 844, 2],
  ]) {
    const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: dpr });
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.goto(new URL("?region=baltic&day=2026-12-18", base).href);
    await page.locator("#summary b").waitFor();
    await page.locator("#outline").scrollIntoViewIfNeeded();
    const results = await page.evaluate(async () => {
      if (document.querySelector("#region").value !== "baltic" || document.querySelector("#strip :checked").value !== "2026-12-18")
        throw Error("Use a checkout containing the December 18 Baltic grid");
      await document.fonts.ready;
      const canvas = document.querySelector("#outline"),
        rect = canvas.getBoundingClientRect();
      const samples = [];
      const frame = () => new Promise(resolve => requestAnimationFrame(() => resolve(performance.now())));
      // Send one pointer move per frame, including direction changes. Exercise the actual handlers.
      let x = rect.left + rect.width / 2,
        y = rect.top + rect.height / 2;
      const send = (type, dx, dy) =>
        canvas.dispatchEvent(
          new PointerEvent(type, {
            pointerId: 1,
            isPrimary: true,
            pointerType: "mouse",
            clientX: x + dx,
            clientY: y + dy,
            buttons: type === "pointerup" ? 0 : 1,
            bubbles: true,
          })
        );
      // Pointer capture requires a physical pointer. Synthetic moves stay on the canvas already.
      canvas.setPointerCapture = () => {};
      await frame();
      await frame();
      const initial = canvas.toDataURL();
      const median = (a, q) =>
        +a
          .slice()
          .sort((x, y) => x - y)
          [Math.floor(a.length * q)].toFixed(2);
      for (const action of ["drag", "wheel"]) {
        if (action === "drag") send("pointerdown", 0, 0);
        const times = [];
        let last = await frame();
        for (let j = 0; j < 64; j++) {
          if (action === "drag")
            send("pointermove", Math.round(84 * Math.sin(j * 0.12)), Math.round(47 * Math.sin(j * 0.18)));
          else
            canvas.dispatchEvent(
              new WheelEvent("wheel", { clientX: x, clientY: y, deltaY: j % 16 < 8 ? -90 : 90, cancelable: true })
            );
          const now = await frame();
          if (j >= 4) times.push(now - last);
          last = now;
        }
        if (action === "drag") {
          send("pointerup", 0, 0);
          if (canvas.toDataURL() === initial) throw Error("Drag did not change the map");
        }
        samples.push({
          action,
          median_ms: median(times, 0.5),
          p95_ms: median(times, 0.95),
          over_25ms: times.filter(t => t > 25).length,
          frames: times.length,
        });
        await new Promise(resolve => setTimeout(resolve, 300));
      }
      // Exercise zoom-out after the higher-resolution layer has been rebuilt.
      const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
      const wheel = deltaY =>
        canvas.dispatchEvent(new WheelEvent("wheel", { clientX: x, clientY: y, deltaY, cancelable: true }));
      document.querySelector("#home").click();
      await wait(400);
      const home = canvas.toDataURL();
      for (let j = 0; j < 9; j++) {
        wheel(-90);
        await frame();
      }
      await wait(400);
      if (home === canvas.toDataURL()) throw Error("Zoom did not change the map");
      const outward = [];
      for (let j = 0; j < 9; j++) {
        const t = await frame();
        wheel(90);
        outward.push((await frame()) - t);
      }
      samples.push({ action: "zoom out after rest", max_ms: Math.max(...outward).toFixed(1) });
      document.querySelector("#home").click();
      await wait(400);
      if (home !== canvas.toDataURL()) throw Error("Reset did not restore the original map");
      return samples;
    });
    if (errors.length) throw Error(errors.join(", "));
    console.log(width, height, dpr, JSON.stringify(results));
    await page.close();
  }
} finally {
  await browser.close();
}
