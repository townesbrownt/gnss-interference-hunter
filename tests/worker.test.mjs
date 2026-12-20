import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

test("street map retries an unavailable advertised source layer without rebuilding the public grid", async () => {
  const revoked = [];
  let responses = 0,
    builds = 0,
    grids = 0,
    last;
  const worker = {
    AbortController,
    Blob,
    importScripts() {},
    URL: { createObjectURL: () => "blob:" + ++builds, revokeObjectURL: url => revoked.push(url) },
    fetch: async path => {
      if (path.endsWith("-sources.json")) {
        return { ok: ++responses > 1, json: async () => ({ sources: [] }) };
      }
      grids++;
      return { ok: true, json: async () => ({ cells: {} }) };
    },
    postMessage: v => {
      last = v.result;
    },
  };
  runInNewContext(readFileSync(new URL("../site/worker.js", import.meta.url), "utf8"), worker);
  const select = (day, region = "baltic") => worker.onmessage({ data: { entry: { day, region, sources: true } } });
  await select("a");
  assert.equal(last.sources, null);
  await select("a");
  assert.equal(last.sources.length, 0);
  await select("a");
  assert.deepEqual([responses, grids, builds], [2, 1, 1]);
  for (const day of ["b", "c", "d"]) await select(day, "other");
  assert.deepEqual(revoked, ["blob:1"]);
  assert.equal(responses, 2);
});
