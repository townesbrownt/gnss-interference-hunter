import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { runInNewContext } from "node:vm";
import * as coverage from "../site/coverage.mjs";
import { classify, dayScale, deltaScale } from "../site/render.mjs";
import { REGIONS, place } from "../site/places.mjs";

const h3 = createRequire(import.meta.url)("../site/vendor/h3.js");
const site = new URL("../site/", import.meta.url);

test("class limits: only a true zero is 0%, and edges belong to the higher class", () => {
  const day = v => classify(dayScale, v);
  assert.deepEqual([0, 1 / 5000, 0.05, 0.15, 3 / 10, 0.6, 1].map(day), [0, 1, 2, 3, 4, 5, 5]);
  const change = v => classify(deltaScale, v);
  // 0.3 - 0.2 and 0.2 - 0.3 miss a tenth by a rounding error and still count as ten points
  assert.deepEqual([-1, 0.2 - 0.3, -0.05, 1 / 3 - 2 / 6, 0.05, 0.3 - 0.2, 1].map(change), [0, 0, 1, 2, 3, 4, 4]);
});

test("a missing or unusable source file never costs the daily cells", async () => {
  const cell = h3.latLngToCell(55, 20, 6),
    source = h3.latLngToCell(55, 20, 5);
  let replies;
  const run = async files => {
    const worker = {
      importScripts() {},
      h3,
      coverage,
      fetch: async url => ({ ok: url in files, json: async () => files[url] }),
      postMessage: v => (replies = v),
    };
    const code = readFileSync(new URL("data-worker.js", site), "utf8").replace('import("./coverage.mjs")', "coverage");
    runInNewContext(code, worker);
    await worker.onmessage({ data: { entry: { region: "baltic", day: "d2", sources: true }, previous: { region: "baltic", day: "d1" } } });
    return replies;
  };
  const day = d => ({ region: "baltic", day: d, res: 6, cells: { [cell]: [5, 2, 2, 0] } });
  const good = { "data/baltic/d2.json": day("d2") },
    named = s => ({ ...good, "data/baltic/d2-sources.json": s });
  let got = await run(good);
  assert.equal(got.ids.length, 1);
  assert.equal(got.sources, null);
  assert.equal(got.hasPrevious, false);
  got = await run(named({ res: 5, sources: [{ cell: source, windows: 2, radius_km: 25 }] }));
  assert.equal(got.sources[0].radius, 25);
  assert.equal(got.spots, undefined); // an older file, not a day without spoofing
  assert.equal((await run({ ...good, "data/baltic/d2.json": { ...day("d2"), spots: [{ cell, aircraft: 9 }] } })).spots[0].aircraft, 9);
  // finer than the publishing policy: refuse it
  got = await run(named({ res: 5, sources: [{ cell, windows: 2, radius_km: 25 }] }));
  assert.equal(got.sources, null);
  assert.equal(got.ids.length, 1);
  assert.ok((await run({ ...good, "data/baltic/d2.json": { ...day("d2"), cells: { [cell]: [2, 1, 1, 0] } } })).error);
});

test("place names read naturally", () => {
  assert.equal(place([54.71, 20.51]), "Near Kaliningrad");
  assert.equal(place([54.71 + 40 / 111.195, 20.51]), "About 40 km N of Kaliningrad");
});

test("the map's region boxes match the pipeline's", () => {
  const source = readFileSync(new URL("../src/gnss_hunter/ingest.py", import.meta.url), "utf8");
  for (const [id, { box: [w, s, e, n] }] of Object.entries(REGIONS)) {
    const [, numbers] = source.match(new RegExp(`"${id}": \\(([^)]+)\\)`));
    assert.deepEqual(numbers.split(",").map(Number), [s, n, w, e]);
  }
});
