// node scripts/bench_coverage.mjs [region] [day]   (local public files only)
import { readFileSync } from "node:fs";
import { performance } from "node:perf_hooks";
import assert from "node:assert/strict";
import { indexCounts, packCounts, summary, MAX_SUPPORT } from "../site/coverage.mjs";

const read = file => JSON.parse(readFileSync(new URL("../site/data/" + file + ".json", import.meta.url)));
const all = read("index");
const [region = "baltic", day = all.find(d => d.region === region)?.day] = process.argv.slice(2);
const list = all.filter(e => e.region === region && e.day < day).sort((a, b) => b.day.localeCompare(a.day));
const cells = read(region + "/" + day).cells,
  previous = list.length ? read(region + "/" + list[0].day).cells : {};
const ids = Object.keys(cells),
  counts = packCounts(ids, cells, previous);
const start = performance.now(),
  index = indexCounts(counts),
  build = performance.now() - start;
const queries = [];
for (let min = 3; min <= MAX_SUPPORT; min++)
  for (const [both, stress] of [
    [false, false],
    [true, false],
    [true, true],
  ]) {
    for (let k = 1; k <= 3; k++) queries.push([min, k, both, stress]);
  }
function scan(min, k, both, stress) {
  let n = 0,
    hit = 0;
  for (let i = 0; i < counts.length; i += 8) {
    const a = counts[i],
      b = counts[i + 4];
    if (a < min || (both && b < min)) continue;
    n++;
    if (
      stress
        ? (counts[i + k] - 1) / a > (counts[i + 4 + k] + 1) / b
        : both
          ? counts[i + k] / a > counts[i + 4 + k] / b
          : counts[i + k] > 0
    )
      hit++;
  }
  return [n, hit];
}
const lookup = (...args) => summary(index, ...args);
for (const q of queries) assert.deepEqual(lookup(...q), scan(...q));
let check = 0;
function time(fn, loops) {
  const ms = [];
  for (let i = 0; i < 5; i++) {
    const t = performance.now();
    for (let j = 0; j < loops; j++) for (const q of queries) check += fn(...q)[1];
    ms.push((performance.now() - t) / loops);
  }
  return ms.sort((a, b) => a - b)[2];
}
const slow = time(scan, 1),
  fast = time(lookup, 500);
console.log({
  region,
  day,
  cells: ids.length,
  queries: queries.length,
  build_ms: build,
  scan_ms: slow,
  indexed_ms: fast,
  reuse_speedup: slow / fast,
  including_build: slow / (fast + build),
  check,
});
