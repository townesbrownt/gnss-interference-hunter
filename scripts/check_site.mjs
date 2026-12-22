// Exercise the page in Chrome. Serve site/ first, then: node scripts/check_site.mjs BASE_URL [toolkit-directory] [--online]
// Without --online every outside request is blocked, which also proves the atlas works offline.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { resolve } from "node:path";
const [base = "http://127.0.0.1:8000/", toolkit = "."] = process.argv.slice(2).filter(a => a !== "--online");
const online = process.argv.includes("--online");
const { chromium } = createRequire(resolve(toolkit, "package.json"))("playwright-core");
const browser = await chromium.launch({ channel: "chrome", headless: true });
const errors = [];
async function open(query, options) {
  const p = await browser.newPage({ viewport: { width: 1280, height: 900 }, ...options });
  p.on("pageerror", e => errors.push(e.message));
  if (!online) await p.route("**/*", r => (r.request().url().startsWith(base) ? r.continue() : r.abort()));
  await p.goto(new URL(query, base).href);
  await p.locator("#summary b").waitFor();
  return p;
}
const pixels = async p => {
  await p.waitForTimeout(350);
  return p.locator("#outline").evaluate(c => c.toDataURL());
};
const tip = p => p.locator("#tip:not([hidden])").textContent();
try {
  // every published region-day loads, and the headline agrees with the index
  const p = await open("");
  const index = await p.evaluate(() => fetch("data/index.json").then(r => r.json()));
  for (const { region, day, counts, sources } of index) {
    await p.selectOption("#region", region);
    await p.locator(`#strip [value="${day}"]`).check({ force: true });
    await p.waitForFunction(d => document.querySelector("#summary b") && location.search.includes(d), "day=" + day);
    assert.equal(await p.locator("#summary b").textContent(), counts[1].toLocaleString("en-US"), region + day);
    if (sources) assert.match(await p.locator("#sourceNote").textContent(), /Select one|None passed/);
  }
  await p.close();

  const a = await open("?region=baltic&day=2026-12-13");
  const start = await pixels(a);
  await a.locator("#sourceList button").first().click();
  assert.notEqual(await pixels(a), start, "selecting a jammer zooms to it");
  const box = await a.locator("#outline").boundingBox();
  await a.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  assert.match(await tip(a), /Likely jammer 1.*not a confirmed site/s);
  await a.click("#home");
  assert.equal(await pixels(a), start, "reset restores the first view");
  await a.uncheck("#rings");
  assert.notEqual(await pixels(a), start);
  await a.check("#rings");
  await a.check("#compare");
  assert.match(await a.locator("#dateTitle").textContent(), /→/);
  assert.equal(await a.locator("#sourceList button").count(), 0);
  await a.check("#stress");
  await a.locator("#support").fill("20");
  assert.match(await a.locator("#summary").textContent(), /rose after the check/);
  await a.uncheck("#compare");
  await a.locator("#support").fill("3");
  assert.equal(await pixels(a), start, "undoing every option restores the first view");
  await a.locator("#strip :checked").focus();
  await a.keyboard.press("ArrowLeft");
  await a.waitForFunction(() => location.search.includes("2026-12-12"));
  assert.equal(await a.evaluate(() => document.activeElement.value), "2026-12-12", "arrow keys step through days");
  // a slow answer for an earlier day must not replace a later choice
  for (const day of ["10", "15", "11", "16"]) await a.locator(`#strip [value="2026-12-${day}"]`).check({ force: true });
  await a.locator("#summary b").waitFor();
  assert.match(await a.locator("#dateTitle").textContent(), /16 Dec/);
  // a day that fails says so, shows no other day's cells, and can be retried
  let broken = true;
  await a.route("**/data/baltic/2026-12-10*", r => (broken ? r.abort() : r.continue()));
  const day = a.locator('#strip [value="2026-12-10"]');
  await day.check({ force: true });
  await a.waitForFunction(() => /Could not load/.test(document.querySelector("#message").textContent));
  broken = false;
  await day.click({ force: true });
  await a.locator("#summary b").waitFor();
  await a.close();

  // false positions are marks like the jammers: listed, selectable, and switched off on their own
  const f = await open("?region=east_med&day=2026-12-15&kind=s");
  assert.match(await f.locator("#spotList button").first().textContent(), /Amman, claimed by \d+ aircraft/);
  assert.ok(await f.locator("#rings").isDisabled());
  const marked = await pixels(f);
  await f.uncheck("#falseSpots");
  assert.notEqual(await pixels(f), marked);
  await f.locator("#spotList button").first().click();
  assert.ok(await f.isChecked("#falseSpots"));
  await f.locator("#spotList button").first().press("Enter");
  assert.equal(await f.evaluate(() => document.activeElement.closest("ol")?.id), "spotList", "the keyboard keeps its place");
  const around = await f.locator("#outline").boundingBox();
  await f.mouse.click(around.x + around.width / 2, around.y + around.height / 2);
  assert.match(await tip(f), /False position A/);
  await f.close();

  // playback goes through every day in order, and stops when someone chooses a day
  const m = await open("?region=black_sea&day=2026-12-18");
  await m.click("#play");
  await m.waitForFunction(() => document.querySelector("#play").textContent === "Play days", null, { timeout: 20000 });
  const last = index.find(e => e.region === "black_sea").day;
  assert.ok(m.url().includes(last), "playback ends on the newest day");
  await m.click("#play");
  await m.waitForFunction(() => location.search.includes("2026-12-10"));
  await m.locator('#strip [value="2026-12-16"]').check({ force: true });
  await m.waitForTimeout(1600);
  assert.ok(m.url().includes("2026-12-16"), "choosing a day stops playback");
  await m.close();

  // two fingers zoom around their midpoint on the outline
  const phone = await open("?region=baltic", { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  assert.equal(await phone.evaluate(() => document.documentElement.scrollWidth), 390, "no sideways scrolling");
  const before = await pixels(phone);
  await phone.locator("#outline").evaluate(c => {
    c.setPointerCapture = () => {};
    const r = c.getBoundingClientRect();
    const send = (type, id, x) =>
      c.dispatchEvent(new PointerEvent(type, { pointerId: id, pointerType: "touch", isPrimary: id === 1, clientX: r.left + x, clientY: r.top + 150 }));
    send("pointerdown", 1, 150), send("pointerdown", 2, 200);
    for (let i = 1; i <= 10; i++) send("pointermove", 1, 150 - 5 * i), send("pointermove", 2, 200 + 5 * i);
    send("pointerup", 1, 100), send("pointerup", 2, 250);
  });
  assert.notEqual(await pixels(phone), before, "pinch zooms");
  await phone.close();

  const s = await open("detail.html?region=baltic&day=2026-12-13&kind=j");
  if (online) {
    await s.waitForFunction(() => document.querySelector("#outline").hidden, null, { timeout: 30000 });
    await s.waitForTimeout(2500);
    assert.equal(await s.locator("#streets button.pin").count(), await s.locator("#sourceList button").count());
    await s.locator("#streets button.pin").first().click();
    assert.match(await tip(s), /Likely jammer 1/);
    await s.locator("#sourceList button").first().click();
    await s.check("#compare");
    await s.check("#stress");
    assert.equal(await s.locator("#streets button.pin").count(), 0);
    await s.waitForTimeout(800);
    await s.locator("#view label").first().click();
    assert.ok(await s.locator("#outline").isVisible());
    // coming back keeps the place, and a day that fails to load leaves nothing from the last one
    await s.click("#home");
    const width = () => s.evaluate(() => new Promise(ok => setTimeout(() => ok(document.querySelector("#streets canvas").clientWidth), 500)));
    const pins = s.locator("#streets button.pin"),
      gap = async () => {
        const [p, q] = [await pins.nth(0).boundingBox(), await pins.nth(1).boundingBox()];
        return Math.hypot(p.x - q.x, p.y - q.y);
      };
    await s.uncheck("#compare");
    await s.locator("#view label").nth(1).click();
    await width();
    const first = await gap();
    for (const i of [0, 1]) await s.locator("#view label").nth(i).click();
    await width();
    assert.ok(Math.abs((await gap()) / first - 1) < 0.05, "streets keep their zoom");
    await s.locator("#view label").first().click();
    await s.route("**/data/baltic/2026-12-10*", r => r.abort());
    await s.locator('#strip [value="2026-12-10"]').check({ force: true });
    await s.waitForFunction(() => /Could not load/.test(document.querySelector("#message").textContent));
    await s.locator("#view label").nth(1).click();
    assert.equal(await pins.count(), 0, "no pins from another day");
    assert.match(await s.locator("#message").textContent(), /Could not load/);

    // changing back and forth while streets load
    const slow = await open("?region=baltic&day=2026-12-13");
    await slow.route("**/styles/positron", async r => (await new Promise(ok => setTimeout(ok, 2000)), r.continue()));
    await slow.locator("#view label").nth(1).click();
    await slow.locator("#view label").first().click();
    assert.ok(await slow.locator("#message").isHidden());
    assert.equal(await slow.evaluate(() => document.elementFromPoint(400, 500).id), "outline", "the outline still answers");
    await slow.locator("#view label").nth(1).click();
    await slow.waitForFunction(() => document.querySelector("#outline").hidden, null, { timeout: 30000 });
    await slow.waitForTimeout(1500);
    assert.equal(await slow.locator("#streets canvas").count(), 1, "one map");
    assert.equal(await slow.locator("#streets button.pin").count(), 3);
    await slow.locator("#streets canvas").focus();
    await slow.keyboard.press("Enter");
    await tip(slow);
    await slow.close();
  } else {
    await s.waitForFunction(() => /internet connection/.test(document.querySelector("#message").textContent));
    assert.ok(await s.locator("#outline").isVisible(), "offline falls back to the outline");
  }
  assert.match(s.url(), /kind=j/);
  assert.deepEqual(errors, []);
  console.log("site checks passed", online ? "(online)" : "(offline)", index.length, "region-days");
} finally {
  await browser.close();
}
